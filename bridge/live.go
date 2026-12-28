//go:build ezviz_live

package main

import "github.com/AlexxIT/go2rtc/pkg/ezviz"

type camera struct{ client *ezviz.Client }

func dial(r request) (stream, error) {
	client, err := ezviz.DialMainland(r.Serial, r.Session)
	if err != nil {
		return nil, invalid
	}
	return &camera{client}, nil
}
func (s *camera) close() { s.client.Close() }
func (s *camera) next() (byte, []byte, error) {
	f, err := s.client.ReadFrame()
	if err != nil || f == nil {
		return 0, nil, invalid
	}
	switch f.Codec {
	case ezviz.CodecH264:
		return 4, f.Payload, nil
	case ezviz.CodecH265:
		return 5, f.Payload, nil
	default:
		return 0, nil, nil
	}
}
