"""Session overlay for the pinned go2rtc revision. No new network calls."""
import hashlib

SESSION = "a4c85df38c2ad126078c8f8b29467a34c8b4bf247ad084ea8e7c79ebc7b98caa"


def change(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise SystemExit("unexpected go2rtc dynamic endpoint source")
    return text.replace(anchor, replacement)


def client_overlay(text):
    anchor = "sess, err := newSession(cfg)"
    text = change(text, anchor, '''if _, mainland := api.http.Transport.(mainlandTransport); mainland && p2p.netStreamPort == 0 {
        cfg.mainlandDynamic = true
    }
    ''' + anchor)
    return change(text, 'if deviceIP != "" {', '''if cfg.mainlandDynamic {
        sess.mu.Lock()
        if sess.devicePeer != nil { c.remoteAddr = sess.devicePeer.String() }
        sess.mu.Unlock()
    } else if deviceIP != "" {''')


def session_overlay(source, dest):
    text = source.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != SESSION:
        raise SystemExit("unexpected go2rtc session source")
    text = change(text, "type sessionConfig struct {",
                  "type sessionConfig struct {\n\tmainlandDynamic bool")
    # Use the existing wait budget. In dynamic mode a confirmed peer is required.
    anchor = "if s.waitFor(s.punchCh, 10*time.Second) {"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic {
        return s.awaitMainlandPeer(10*time.Second)
    }
    ''' + anchor)
    anchor = "func (s *session) handlePacket(buf []byte, src *net.UDPAddr) {"
    text = change(text, anchor, anchor + '''
    if s.cfg.mainlandDynamic && !s.mainlandServer(src) && !s.mainlandDevice(src) {return}''')
    anchor = "s.handleSetupResponse(msg)"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic && !s.mainlandServer(src) {return}
        ''' + anchor)
    anchor = "s.handlePunchRequest(src)"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic && !s.mainlandDevice(src) {return}
        ''' + anchor)
    # Accept at most one announced candidate, only for the selected device.
    anchor = "s.deviceStreamPort = port"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic {
                        if s.deviceStreamPort != 0 || s.devicePeer != nil ||
                            !net.ParseIP(addr[:idx]).Equal(net.ParseIP(s.cfg.devicePublicIP)) {
                            s.mu.Unlock()
                            return
                        }
                        mainlandStage("dynamic_announced")
                    }
                    ''' + anchor)
    anchor = "if peer == nil {"
    text = change(text, anchor, anchor + '''
        if s.cfg.mainlandDynamic { return }''')
    dest.write_text(text, encoding="utf-8", newline="\n")
