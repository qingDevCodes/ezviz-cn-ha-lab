"""Build a pinned go2rtc checkout with a temporary, non-destructive Go overlay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from dynamic import client_overlay, session_overlay

HERE = Path(__file__).resolve().parent
REV = "1c84d99212769dec3e43c3ebe7f2ecad2d02fc32"
CLIENT = "d49c5c0254f9ae73a3293b9d8d14a5581f4a5768dac10d83df23ecd1ca13797c"


def overlay(root, work, testing=False, registration=False, wake=False):
    pkg = root / "pkg" / "ezviz"
    source = pkg / "client.go"
    original = source.read_text(encoding="utf-8")
    anchor = "p2p, err := api.getP2PConfig(c.cfg.serial)"
    if hashlib.sha256(original.encode()).hexdigest() != CLIENT or original.count(anchor) != 1:
        raise SystemExit("unexpected go2rtc client source")
    split = """return c.connectAuthenticated(api)
}

func (c *Client) connectAuthenticated(api *apiClient) error {
    """
    modified = work / "client.go"
    patched = original.replace(anchor, split + anchor)
    for point, stage in [
        (anchor, "device_lookup"),
        ("secret, err := api.getP2PSecret()", "stream_authorization"),
        ("linkKey := []byte(p2p.secretKey)", "auth_device_check"),
        ("servers := p2p.servers", "auth_server_check"),
        ("stop, err := c.cfg.effectiveStop()", "auth_playback_check"),
        ("sess, err := newSession(cfg)", "session_create"),
        ("if err := sess.start(); err != nil {", "session_start"),
    ]:
        if patched.count(point) != 1:
            raise SystemExit("unexpected go2rtc playback stage")
        patched = patched.replace(point, f'mainlandStage("{stage}")\n\t' + point)
    patched = patched.replace(anchor, "p2p, err := lookupDevice(api, c.cfg.serial)")
    modified.write_text(client_overlay(patched), encoding="utf-8")
    extension = work / "mainland.go"
    extension.write_bytes((HERE / "mainland.go.in").read_bytes())
    mapping = {str(source): str(modified), str(pkg / extension.name): str(extension)}
    if registration:
        # Decode the native success field directly, preserving the original
        # JSON. The transport already validated the full v3 configuration.
        api = pkg / "api.go"
        text = api.read_text(encoding="utf-8")
        digest = "a60c090c42e58f3b5f09656e9be96e9ae9c93106887afa1c940e49b5eff5ff84"
        field = 'ServerInfos []apiServer '
        check = 'if out.ResultCode != "0" || out.Secret.Data == "" {'
        if (hashlib.sha256(text.encode()).hexdigest() != digest or
                text.count(field) != 1 or text.count(check) != 1):
            raise SystemExit("unexpected go2rtc P2P response decoder")
        text = text.replace(field, 'Meta struct{ Code json.Number }\n\t\t' + field)
        text = text.replace(check, '_, checked := a.http.Transport.(mainlandTransport)\n\tnative := checked && out.ResultCode == "" && out.Meta.Code.String() == "200"\n'
                            '\tif (!native && out.ResultCode != "0") || out.Secret.Data == "" {')
        adapted = work / "api.go"
        adapted.write_text(text, encoding="utf-8")
        mapping[str(api)] = str(adapted)
    resources = work / "mainland_resources.go"
    resources.write_bytes((HERE / "resources.go.in").read_bytes())
    mapping[str(pkg / resources.name)] = str(resources)
    mapping[str(pkg / "mainland_connection.go")] = str(HERE / "connection" / "connection.go")
    session = work / "session.go"
    session_overlay(pkg / "session.go", session)
    mapping[str(pkg / "session.go")] = str(session)
    wake_file = work / "mainland_wake.go"
    wake_text = (HERE / "wake.go.in").read_text(encoding="utf-8")
    if wake:
        switch = "const useWakeQuery = false"
        if not registration or wake_text.count(switch) != 1:
            raise SystemExit("wake query requires v3 and the expected template")
        wake_text = wake_text.replace(switch, "const useWakeQuery = true")
    wake_file.write_text(wake_text, encoding="utf-8")
    mapping[str(pkg / wake_file.name)] = str(wake_file)
    mapping[str(pkg / "mainland_followup.go")] = str(HERE / "followup.go.in")
    mapping[str(pkg / "mainland_setup.go")] = str(HERE / "setup.go.in")
    helper = work / "mainland_dynamic.go"
    helper.write_bytes((HERE / "dynamic.go.in").read_bytes())
    mapping[str(pkg / helper.name)] = str(helper)
    for suffix in (["", "_test"] if testing else [""]):
        auth = work / f"mainland_authorization{suffix}.go"
        auth.write_bytes((HERE / f"authorization{suffix}.go.in").read_bytes())
        mapping[str(pkg / auth.name)] = str(auth)
    for suffix in (["", "_test"] if testing else [""]):
        route = work / f"mainland_route{suffix}.go"
        source_text = (HERE / f"route{suffix}.go.in").read_text(encoding="utf-8")
        if registration and not suffix:
            switch = "const useRegistrationV3 = false"
            if source_text.count(switch) != 1:
                raise SystemExit("unexpected route template")
            source_text = source_text.replace(switch, "const useRegistrationV3 = true")
        route.write_text(source_text, encoding="utf-8")
        mapping[str(pkg / route.name)] = str(route)
    if testing:
        test = work / "mainland_dynamic_test.go"
        test.write_bytes((HERE / "dynamic_test.go.in").read_bytes())
        mapping[str(pkg / test.name)] = str(test)
    path = work / "overlay.json"
    path.write_text(json.dumps({"Replace": mapping}), encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--registration-v3", action="store_true",
                        help="select experimental v3 registration instead of the legacy route")
    parser.add_argument("--wake-query", action="store_true",
                        help="opt in to one sensitivity query before dynamic setup (v3 only)")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("cb1-bridge"))
    args = parser.parse_args()
    root = args.checkout.resolve()
    env = dict(os.environ, GOWORK="off", GOTOOLCHAIN="local", GOPROXY="off",
               GOFLAGS="", CGO_ENABLED="0")
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != REV:
        raise SystemExit("wrong go2rtc revision")
    if subprocess.check_output(["git", "status", "--porcelain", "--", "pkg", "go.mod", "go.sum"],
                               cwd=root):
        raise SystemExit("use a clean go2rtc checkout")
    with tempfile.TemporaryDirectory() as tmp:
        path = overlay(root, Path(tmp), args.test, args.registration_v3, args.wake_query)
        tags = "ezviz_live"
        flags = ["-mod=readonly", "-overlay", str(path), "-tags", tags]
        files = [str(HERE / f) for f in ("main.go", "live.go")]
        if args.test:
            env["CB1_TEST_EXPECT_V3"] = "1" if args.registration_v3 else "0"
            subprocess.run(["go", "test", *flags, "-run", "^TestMainland(Dynamic|Auth|Route)$",
                            "./pkg/ezviz"], cwd=root, env=env, check=True)
            cmd = ["go", "test", *flags, *files, str(HERE / "live_test.go")]
        else:
            cmd = ["go", "build", *flags, "-trimpath", "-o", str(args.out.resolve()), *files]
        subprocess.run(cmd, cwd=root, env=env, check=True)


if __name__ == "__main__":
    main()
