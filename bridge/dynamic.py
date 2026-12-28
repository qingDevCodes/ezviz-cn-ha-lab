"""Session overlay for the pinned go2rtc revision. Optional single read before dynamic setup."""
import hashlib

SESSION = "a4c85df38c2ad126078c8f8b29467a34c8b4bf247ad084ea8e7c79ebc7b98caa"


def change(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise SystemExit("unexpected go2rtc dynamic endpoint source")
    return text.replace(anchor, replacement)


def client_overlay(text):
    anchor = 'mainlandStage("session_create")'
    text = change(text, anchor, '''if _, mainland := api.http.Transport.(mainlandTransport); mainland && p2p.netStreamPort == 0 {
        cfg.mainlandDynamic = true
        if err := api.mainlandWake(c.cfg.serial); err != nil { return err }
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
    text = change(text, "type session struct {", "type session struct {\n\tevidence dynamicEvidence")
    loop = "for _, srv := range s.cfg.p2pServers {"
    text = change(text, loop + "\n\t\ts.sendTo(setup, srv.IP, srv.Port)", '''if s.cfg.mainlandDynamic {
        stage := sendMainlandSetup(s.conn, s.cfg.p2pServers, setup)
        mainlandStage(stage)
        if stage == "dynamic_send_failed" {return fmt.Errorf("setup write failed")}
        return s.awaitMainlandPeer(10*time.Second)
    }
    for _, srv := range s.cfg.p2pServers {
        s.sendTo(setup, srv.IP, srv.Port)''')
    text = change(text, 's.closeFrames()\n\t\t\treturn', '''if s.cfg.mainlandDynamic {s.evidence.bits.Or(sawReadFailure)}
            s.closeFrames()
            return''')
    anchor = "switch msg.MsgType {"
    text = change(text, "if err != nil {\n\t\treturn\n\t}\n\n\t" + anchor, '''if err != nil {
        if s.cfg.mainlandDynamic {s.evidence.bits.Or(sawDecodeFailure)}
        return
    }
    ''' + anchor)
    anchor = "s.waitForDataSession(15 * time.Second)"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic {mainlandStage("dynamic_media_wait")}
    ''' + anchor + '''
    if s.cfg.mainlandDynamic && s.getDataSessionID() == 0 {mainlandStage("dynamic_media_timeout")}''')
    anchor = "func (s *session) handlePacket(buf []byte, src *net.UDPAddr) {"
    text = change(text, anchor, anchor + '''
    if s.cfg.mainlandDynamic && !s.observeDynamic(src) {return}''')
    anchor = "if len(ff) == 0 {"
    text = change(text, anchor, anchor + '''
        if s.cfg.mainlandDynamic { s.evidence.bits.Or(sawEmptySetup) }''')
    anchor = "if tag == 0x74 {"
    text = change(text, anchor, anchor + '''
            if s.cfg.mainlandDynamic { s.evidence.bits.Or(sawEndpointField) }''')
    anchor = "s.handleSetupResponse(msg)"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic {
            if !s.mainlandServer(src) {return}
            s.evidence.bits.Or(sawSetup)
        }
        ''' + anchor)
    anchor = "s.handlePunchRequest(src)"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic && !s.mainlandDevice(src) {return}
        ''' + anchor)
    # Accept at most one announced candidate, only for the selected device.
    anchor = "s.deviceStreamPort = port"
    text = change(text, anchor, '''if s.cfg.mainlandDynamic {
                        if !net.ParseIP(addr[:idx]).Equal(net.ParseIP(s.cfg.devicePublicIP)) {
                            s.evidence.bits.Or(sawMismatch)
                            s.mu.Unlock()
                            return
                        }
                        if s.deviceStreamPort != 0 || s.devicePeer != nil {
                            s.mu.Unlock()
                            return
                        }
                        s.evidence.bits.Or(sawCandidate)
                    }
                    ''' + anchor)
    anchor = "if peer == nil {"
    text = change(text, anchor, anchor + '''
        if s.cfg.mainlandDynamic { return }''')
    dest.write_text(text, encoding="utf-8", newline="\n")
