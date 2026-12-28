//go:build !ezviz_live

package main

// The default build cannot contact any account or camera.
func dial(request) (stream, error) { stage("offline_build"); return nil, invalid }
