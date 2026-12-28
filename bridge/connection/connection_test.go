package ezviz

import (
	"encoding/json"
	"testing"
)

func TestConnection(t *testing.T) {
	cases := []struct{ name, section, problem string }{
		{"numeric", `{"A":{"netIp":"192.0.2.1","netStreamPort":1234}}`, ""},
		{"padded", `{"A":{"wanIp":" 192.0.2.1 ","netStreamPort":" 01234 "}}`, ""},
		{"fallback", `{"A":{"wanIp":"0.0.0.0","netIp":"192.0.2.1","netStreamPort":"1234"}}`, ""},
		{"list", `[{"deviceSerial":"B","netIp":"192.0.2.2"},{"deviceSerial":"A","netIp":"192.0.2.1","netStreamPort":1234}]`, ""},
		{"duplicate", `[{"deviceSerial":"A"},{"deviceSerial":"A"}]`, "connection_ambiguous"},
		{"conflict", `{"A":{"deviceSerial":"B"}}`, "connection_ambiguous"},
		{"missing", `null`, "connection_section_missing"},
		{"other", `{"B":{"netIp":"192.0.2.1","netStreamPort":1234}}`, "connection_target_missing"},
		{"local", `{"A":{"localIp":"192.0.2.1","localStreamPort":1234}}`, "connection_local_only"},
		{"shape", `[{"netIp":"192.0.2.1"}]`, "connection_shape"},
		{"unavailable", `{"A":{"netIp":"0.0.0.0","netStreamPort":1234}}`, "connection_address_invalid"},
		{"absent", `{"A":{"netStreamPort":1234}}`, "connection_address_missing"},
		{"zero", `{"A":{"netIp":"192.0.2.1","netStreamPort":0}}`, "connection_port_zero"},
		{"wrong port", `{"A":{"netIp":"192.0.2.1","netStreamPort":65536}}`, "connection_port_invalid"},
		{"no substitution", `{"A":{"netIp":"192.0.2.1","localStreamPort":1234},"B":{"netStreamPort":1234}}`, ""},
		{"null", `{"A":{"netIp":"192.0.2.1","netStreamPort":null}}`, ""},
		{"blank", `{"A":{"netIp":"192.0.2.1","netStreamPort":" "}}`, ""},
		{"literal", `{"A":{"netIp":"192.0.2.1","netStreamPort":"null"}}`, "connection_port_invalid"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			for _, key := range []string{"connectionInfos", "CONNECTION"} {
				got, problem := parseConnection(map[string]json.RawMessage{key: json.RawMessage(tc.section)}, "A")
				if problem != tc.problem {
					t.Fatalf("unexpected stage %q", problem)
				}
				dynamic := tc.name == "no substitution" || tc.name == "null" || tc.name == "blank"
				if got.dynamic != dynamic {
					t.Fatal("wrong dynamic policy")
				}
				expected := 1234
				if dynamic {
					expected = 0
				}
				if problem == "" && (got.address != "192.0.2.1" || got.port != expected) {
					t.Fatal("unexpected endpoint")
				}
			}
		})
	}
}
