//go:build ezviz_live

package main

import (
	"encoding/base64"
	"errors"
	"net/http"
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
		if r.Method != "GET" || r.URL.Host != "api.ys7.com" || r.URL.Path != "/v3/userdevices/v1/resources/pagelist" || r.Header.Get("sessionId") != fixture {
			t.Fatal("unexpected request")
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
