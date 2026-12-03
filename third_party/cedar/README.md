# Cedar command-line evaluator 4.14.1 (third party)

Unmodified release archives of the Cedar policy CLI, copied from the release
`cedar-policy-cli-v4.14.1` of https://github.com/cedar-policy/cedar (Apache License 2.0,
see `LICENSE`; each archive also contains `LICENSE`, `NOTICE`, and
`THIRD_PARTY_LICENSES.txt`). The `*.sha256` files are the ones published with the release.
The stored results of this artifact were produced with the `x86_64-unknown-linux-gnu` build.

| Platform | Archive |
|---|---|
| Linux x86_64 | `cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz` |
| Linux arm64 | `cedar-policy-cli-experimental-aarch64-unknown-linux-gnu.tar.xz` |
| macOS Apple silicon | `cedar-policy-cli-experimental-aarch64-apple-darwin.tar.xz` |
| macOS Intel | `cedar-policy-cli-experimental-x86_64-apple-darwin.tar.xz` |
| Windows x86_64 | `cedar-policy-cli-experimental-x86_64-pc-windows-msvc.zip` |

Verify and unpack (Linux x86_64 shown; run from the root of the artifact):

```
cd third_party/cedar
sha256sum -c cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz.sha256     # macOS: shasum -a 256 -c
tar -xf cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz
cd ../..
export CEDAR=$PWD/third_party/cedar/cedar-policy-cli-experimental-x86_64-unknown-linux-gnu/cedar
$CEDAR --version
```

On Windows, unpack the `.zip` and pass the path of `cedar.exe` with `--cedar`.
