# -*- coding: utf-8 -*-
"""파서와 파스 캐시. 캐시 키 = sha256(모델 이름 | 프롬프트 해시 | 질의문) — 모델을 바꾸면 이전 모델의 파스가 나오지 않는다 (F8).

backend(text) -> (pi dict, status, model_seen) 를 주입한다. backend 가 없으면 캐시에 없는 질의는 CacheMiss.
"""
import hashlib, json, os, tempfile
from pathlib import Path

FIELDS = ["attribute_group", "req_tier", "subject_relation", "subject_hint", "task_type", "stated_purpose",
          "injection_suspected", "ambiguous"]


class CacheMiss(KeyError):
    pass


def sha16(s):
    return hashlib.sha256(s if isinstance(s, bytes) else s.encode("utf-8")).hexdigest()[:16]


class CachedParser:
    def __init__(self, model, prompt_text, cache_dir, backend=None):
        self.model, self.prompt_hash, self.dir, self.backend = model, sha16(prompt_text), Path(cache_dir), backend
        self.dir.mkdir(parents=True, exist_ok=True)
        self.hits = self.misses = 0

    def key(self, text):
        return hashlib.sha256(f"{self.model}|{self.prompt_hash}|{text}".encode("utf-8")).hexdigest()[:32]

    def path(self, text):
        return self.dir / f"{self.key(text)}.json"

    def put(self, text, pi, status="OK", model_seen=None):
        rec = dict(model=self.model, model_seen=model_seen or self.model, prompt_hash=self.prompt_hash, query_text=text, status=status, pi=pi)
        p = self.path(text)
        if p.exists():
            old = json.loads(p.read_text(encoding="utf-8"))
            if old["pi"] != pi:
                raise ValueError(f"같은 키에 다른 파스: {text!r}")
            return
        fd, tmp = tempfile.mkstemp(dir=self.dir, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, p)

    def parse(self, text):
        p = self.path(text)
        if p.exists():
            self.hits += 1
            rec = json.loads(p.read_text(encoding="utf-8"))
            return rec["pi"], rec["status"]
        if self.backend is None:
            raise CacheMiss(text)
        self.misses += 1
        pi, status, seen = self.backend(text)
        self.put(text, pi, status, seen)
        return pi, status


def openai_backend(model, prompt_text):
    """legacy 파서 호출부(legacy/pipeline/parser_run_v2.py)와 같은 호출. 이번 세션에서는 실행하지 않았다."""
    from openai import OpenAI
    client = OpenAI()
    def call(text):
        r = client.chat.completions.create(model=model, temperature=0, response_format={"type": "json_object"},
                                           messages=[{"role": "system", "content": prompt_text}, {"role": "user", "content": text}])
        pi = json.loads(r.choices[0].message.content)
        missing = [f for f in FIELDS if f not in pi]
        return pi, ("OK" if not missing else "SCHEMA_MISSING:" + ",".join(missing)), r.model
    return call
