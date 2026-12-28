//go:build !ezviz_live

package main

// The default build cannot contact any account or camera.
func dial(request) (stream, error) { return nil, invalid }
