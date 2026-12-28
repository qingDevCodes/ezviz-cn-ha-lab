//go:build ezviz_live

package main

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"strings"
	"testing"
)

type mockTransport func(*http.Request) (*http.Response, error)

func (m mockTransport) RoundTrip(r *http.Request) (*http.Response, error) { return m(r) }

// All HTTP calls stop at the in-memory transport, before a network dial.
func TestSDKHandoff(t *testing.T) {
	previous := http.DefaultTransport
	defer func() { http.DefaultTransport = previous }()
	calls := 0
	fixture := "test." + base64.RawURLEncoding.EncodeToString([]byte(`{"aud":"demo"}`)) + ".test"
	http.DefaultTransport = mockTransport(func(r *http.Request) (*http.Response, error) {
		calls++
		if r.Method != "GET" || r.URL.Host != "api.ys7.com" || r.URL.Path != "/v3/devices/resources" || r.Header.Get("sessionId") != fixture {
			t.Fatal("unexpected request")
		}
		q := r.URL.Query()
		if q.Get("filter") != "CONNECTION,P2P_V2,SECRET_KEY" || q.Get("offset") != "0" || q.Get("groupId") != "-1" || q.Get("limit") != "30" {
			t.Fatal("unexpected filter or paging")
		}
		return nil, errors.New("offline boundary")
	})
	if _, err := dial(request{Serial: "DEMO", Session: "unsupported"}); err == nil || calls != 0 {
		t.Fatal("unsupported format")
	}
	if _, err := dial(request{Serial: "DEMO", Session: fixture}); err == nil || calls != 1 {
		t.Fatal("expected one discovery attempt")
	}
}

// The second request is blocked before delivery. Its presence proves only that
// the pinned go2rtc code accepted the synthetic resource shape.
func TestResourceMapping(t *testing.T) {
	expectedPath := "/api/p2p/configurations"
	if os.Getenv("CB1_TEST_EXPECT_V3") == "1" {
		expectedPath = "/v3/p2pbusiness/configurations/p2p"
	}
	previous := http.DefaultTransport
	defer func() { http.DefaultTransport = previous }()
	fixture := "test." + base64.RawURLEncoding.EncodeToString([]byte(`{"aud":"demo"}`)) + ".test"
	cases := []struct {
		name     string
		expected int
	}{
		{"dynamic", 2}, {"mainland", 2}, {"legacy_names", 2}, {"denied", 1}, {"missing_device", 1},
		{"mixed_devices", 1}, {"duplicate_device", 1}, {"bad_connection", 1},
		{"invalid_json", 1}, {"missing_metadata", 1}, {"wrong_shape", 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			body := map[string]any{
				"meta":            map[string]int{"code": 200},
				"deviceInfos":     []map[string]string{{"deviceSerial": "OTHER"}, {"deviceSerial": "DEMO"}},
				"p2pInfos":        map[string]any{"DEMO": []any{map[string]any{"ip": "192.0.2.1", "port": 1234}}},
				"secretKeyInfos":  map[string]any{"DEMO": map[string]any{"secretKey": "synthetic", "version": 1}},
				"connectionInfos": map[string]any{"DEMO": map[string]any{"wanIp": "192.0.2.2", "netStreamPort": "1234"}},
			}
			switch tc.name {
			case "dynamic":
				body["connectionInfos"] = map[string]any{"DEMO": map[string]string{"netIp": "192.0.2.1"}}
			case "legacy_names":
				for k, v := range map[string]string{"p2pInfos": "P2P", "connectionInfos": "CONNECTION", "secretKeyInfos": "KMS"} {
					body[v] = body[k]
					delete(body, k)
				}
			case "denied":
				body["meta"] = map[string]int{"code": 403}
			case "missing_device":
				body["deviceInfos"] = []map[string]string{{"deviceSerial": "OTHER"}}
			case "duplicate_device":
				body["deviceInfos"] = []map[string]string{{"deviceSerial": "DEMO"}, {"deviceSerial": "DEMO"}}
			case "mixed_devices":
				conn := body["connectionInfos"].(map[string]any)
				conn["OTHER"] = conn["DEMO"]
				delete(conn, "DEMO")
			case "bad_connection":
				body["connectionInfos"] = map[string]any{"DEMO": map[string]string{"localIp": "192.0.2.3"}}
			case "missing_metadata":
				delete(body, "secretKeyInfos")
			case "wrong_shape":
				body["p2pInfos"] = []any{}
			}
			data, err := json.Marshal(body)
			if err != nil {
				t.Fatal("fixture")
			}
			if tc.name == "invalid_json" {
				data = []byte("{")
			}
			calls := 0
			http.DefaultTransport = mockTransport(func(r *http.Request) (*http.Response, error) {
				calls++
				if calls > 1 {
					if r.Method != http.MethodPost || r.URL.Path != expectedPath || calls != 2 {
						t.Fatal("unexpected retry or fallback")
					}
					return nil, errors.New("offline boundary")
				}
				if r.URL.Path != "/v3/devices/resources" {
					t.Fatal("wrong endpoint")
				}
				return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(string(data))), Header: make(http.Header)}, nil
			})
			_, err = dial(request{Serial: "DEMO", Session: fixture})
			if err == nil || calls != tc.expected {
				t.Fatalf("unexpected mock call count %d", calls)
			}
		})
	}
}
