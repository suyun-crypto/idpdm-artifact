# -*- coding: utf-8 -*-
"""D8 의 LLM 호출부. 표준 라이브러리(urllib)만 쓴다. 엔진·독립 정답 경로·판정기 코드를 가져오지 않는다.

  캐시     호출마다 cache/<회사>/<키>.json 에 응답을 저장한다. 키 = sha256(회사|모델|system|user|max_tokens|temperature|json).
           다시 실행하면 캐시에 없는 것만 부른다.
  오류     auth / credit / network_policy  → 재시도하지 않고 ProviderBlocked (그 회사의 호출을 멈춘다)
           rate_limit / server             → 간격을 두고 다시 시도, 계속 실패하면 ProviderStalled
           timeout (응답 없음)             → 두 번 다시 시도, 계속 실패하면 ProviderStalled(kind="timeout")
  .env     키의 값은 출력하지 않는다. 이름이 있는지만 돌려준다.
"""
import hashlib, json, os, re, socket, ssl, tempfile, time, urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(__file__).resolve().parent / "cache"
URL = {"anthropic": "https://api.anthropic.com/v1", "openai": "https://api.openai.com/v1"}
KEY = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
RETRY_WAITS = (2, 5, 15, 30)      # rate_limit, server
TIMEOUT_S = 60


class ProviderBlocked(Exception):
    """재시도해도 풀리지 않는 막힘: auth(인증·권한), credit(크레딧·결제), network_policy(작업 공간의 네트워크 정책)."""
    def __init__(self, provider, kind, status, message):
        super().__init__(f"{provider}: {kind} (HTTP {status}) {message}"); self.provider, self.kind, self.status, self.message = provider, kind, status, message


class ProviderStalled(Exception):
    """다시 시도해도 계속 실패: rate_limit, server, timeout."""
    def __init__(self, provider, kind, status, message):
        super().__init__(f"{provider}: {kind} (HTTP {status}) {message}"); self.provider, self.kind, self.status, self.message = provider, kind, status, message


def load_env():
    """.env 에서 두 키를 읽는다. 05.diagnosis 의 러너와 같이 이미 설정된 환경 변수가 있으면 그것을 쓰고(.env 로 덮어쓰지 않는다),
    없을 때만 .env 의 값을 쓴다. 값은 돌려주지 않고 어디서 읽었는지만 돌려준다: 'env' | '.env' | None."""
    src = {p: ("env" if os.environ.get(k) else None) for p, k in KEY.items()}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if m and m.group(1) in KEY.values():
            v = m.group(2).strip().strip('"').strip("'")
            prov = next(p for p, k in KEY.items() if k == m.group(1))
            if v and not os.environ.get(m.group(1)):
                os.environ[m.group(1)] = v; src[prov] = ".env"
    return src


def _ctx():
    for c in (os.environ.get("SSL_CERT_FILE"), os.environ.get("REQUESTS_CA_BUNDLE"), os.environ.get("CURL_CA_BUNDLE"), "/etc/ssl/certs/ca-certificates.crt"):
        if c and Path(c).exists():
            return ssl.create_default_context(cafile=c)
    return ssl.create_default_context()


def _headers(provider):
    k = os.environ.get(KEY[provider], "")
    if provider == "anthropic":
        return {"x-api-key": k, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    return {"Authorization": "Bearer " + k, "Content-Type": "application/json"}


def classify(provider, status, body):
    """HTTP 오류 → (종류, 메시지). 메시지에는 회사가 돌려준 오류 문구만 담는다."""
    try:
        e = json.loads(body).get("error", {}); msg = str(e.get("message", ""))[:300]; code = str(e.get("code") or e.get("type") or "")
    except Exception:
        msg, code = body[:300], ""
    low = (msg + " " + code).lower()
    if status == 401: return "auth", msg or code
    if status == 402 or "credit balance" in low or "insufficient_quota" in low or "billing" in low or "exceeded your current quota" in low: return "credit", msg or code
    if status == 403: return "auth", msg or code
    if status == 429: return "rate_limit", msg or code
    if status >= 500: return "server", msg or code
    return "request", msg or code


def _http(provider, path, payload=None):
    req = urllib.request.Request(URL[provider] + path, headers=_headers(provider), data=None if payload is None else json.dumps(payload).encode("utf-8"),
                                 method="GET" if payload is None else "POST")
    tries_to, i = 0, 0
    while True:
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=_ctx()) as r:
                return json.loads(r.read().decode("utf-8")), time.time() - t0
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace"); kind, msg = classify(provider, e.code, body)
            if kind in ("auth", "credit"): raise ProviderBlocked(provider, kind, e.code, msg)
            if kind in ("rate_limit", "server"):
                if i >= len(RETRY_WAITS): raise ProviderStalled(provider, kind, e.code, msg)
                time.sleep(RETRY_WAITS[i]); i += 1; continue
            raise RequestError(provider, e.code, msg)
        except (socket.timeout, TimeoutError):
            if tries_to >= 2: raise ProviderStalled(provider, "timeout", None, f"{TIMEOUT_S}초 안에 응답 없음")
            tries_to += 1; continue
        except (urllib.error.URLError, OSError) as e:
            s = str(getattr(e, "reason", e))
            if "timed out" in s.lower():
                if tries_to >= 2: raise ProviderStalled(provider, "timeout", None, f"{TIMEOUT_S}초 안에 응답 없음")
                tries_to += 1; continue
            if "Tunnel connection failed" in s or "403" in s:
                raise ProviderBlocked(provider, "network_policy", None, "작업 공간의 프록시가 연결을 거절함: " + s[:120])
            raise ProviderStalled(provider, "network", None, s[:200])


class RequestError(Exception):
    def __init__(self, provider, status, message):
        super().__init__(f"{provider}: request (HTTP {status}) {message}"); self.provider, self.status, self.message = provider, status, message


def list_models(provider):
    out, path = [], "/models?limit=1000" if provider == "anthropic" else "/models"
    d, _ = _http(provider, path)
    for m in d.get("data", []):
        out.append(dict(id=m["id"], created=m.get("created_at") or m.get("created")))
    return out


def _key(provider, model, system, user, max_tokens, temperature, want_json, extra=None):
    return hashlib.sha256(json.dumps([provider, model, system, user, max_tokens, temperature, want_json] + ([extra] if extra else []), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:32]


def call(provider, model, system, user, max_tokens=400, temperature=0, want_json=False, tag="", extra=None):
    """-> dict(text, in_tokens, out_tokens, latency, model_seen, cached, stop, temperature_sent)"""
    """extra: 요청 본문에 그대로 더할 항목 (예: {"thinking": {...}}, {"reasoning_effort": "none"}). 캐시 키에 들어간다."""
    k = _key(provider, model, system, user, max_tokens, temperature, want_json, extra)
    p = CACHE / provider / f"{k}.json"
    if p.exists():
        return dict(json.loads(p.read_text(encoding="utf-8")), cached=True)
    temp_sent = temperature
    def body(with_temp):
        if provider == "anthropic":
            b = dict(model=model, max_tokens=max_tokens, system=system, messages=[dict(role="user", content=user)])
        else:
            b = dict(model=model, max_completion_tokens=max_tokens, messages=[dict(role="system", content=system), dict(role="user", content=user)])
            if want_json: b["response_format"] = {"type": "json_object"}
        if with_temp and temperature is not None: b["temperature"] = temperature
        if extra: b.update(extra)
        return b
    path = "/messages" if provider == "anthropic" else "/chat/completions"
    try:
        d, lat = _http(provider, path, body(True))
    except RequestError as e:
        if "temperature" not in e.message.lower(): raise
        d, lat = _http(provider, path, body(False)); temp_sent = None      # 이 모델은 temperature 를 받지 않는다
    if provider == "anthropic":
        text = "".join(c.get("text", "") for c in d.get("content", []) if c.get("type") == "text")
        rec = dict(text=text, in_tokens=d["usage"]["input_tokens"], out_tokens=d["usage"]["output_tokens"], model_seen=d.get("model"), stop=d.get("stop_reason"))
    else:
        ch = d["choices"][0]
        rec = dict(text=ch["message"].get("content") or "", in_tokens=d["usage"]["prompt_tokens"], out_tokens=d["usage"]["completion_tokens"], model_seen=d.get("model"), stop=ch.get("finish_reason"))
    rec.update(provider=provider, model=model, latency=round(lat, 3), temperature_sent=temp_sent, max_tokens=max_tokens, tag=tag, key=k, extra=extra,
               system_sha=hashlib.sha256(system.encode("utf-8")).hexdigest()[:16], user=user)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(rec, f, ensure_ascii=False)
    os.replace(tmp, p)
    return dict(rec, cached=False)


RETRY_MAX_TOKENS = 4000      # 출력 상한에서 잘린 응답만 이 상한으로 한 번 더 부른다 (D8, 2026-11-16). 원래 응답은 캐시에 그대로 둔다
TRUNC = ("max_tokens", "length")


def lookup(provider, model, system, user, max_tokens, temperature, want_json):
    """캐시에서 이 호출의 최종 응답을 찾는다. 잘린 응답이면 RETRY_MAX_TOKENS 로 다시 부른 응답을 돌려준다.
    -> (rec 또는 None, 'ok' | 'missing' | 'truncated_no_retry' | 'retried')"""
    p = CACHE / provider / (_key(provider, model, system, user, max_tokens, temperature, want_json) + ".json")
    if not p.exists(): return None, "missing"
    rec = json.loads(p.read_text(encoding="utf-8"))
    if rec.get("stop") not in TRUNC: return rec, "ok"
    p2 = CACHE / provider / (_key(provider, model, system, user, RETRY_MAX_TOKENS, temperature, want_json) + ".json")
    if not p2.exists(): return rec, "truncated_no_retry"
    return json.loads(p2.read_text(encoding="utf-8")), "retried"
