package migrate

import (
	"strings"
	"testing"
)

func TestStripYakouPanelCacheBlock(t *testing.T) {
	in := `<?php
define( 'DB_NAME', 'wp' );
// BEGIN YakouPanel WP Cache
if ( ! defined( 'YAKOUPANEL_CACHE_SOCKET' ) ) define( 'YAKOUPANEL_CACHE_SOCKET', '/run/redis/redis.sock' );
if ( ! defined( 'YAKOUPANEL_CACHE_PREFIX' ) ) define( 'YAKOUPANEL_CACHE_PREFIX', 'src:01ABC' );
// END YakouPanel WP Cache
require_once ABSPATH . 'wp-settings.php';
`
	out := StripYakouPanelCacheBlock(in)
	if strings.Contains(out, "YAKOUPANEL_CACHE_") || strings.Contains(out, "BEGIN YakouPanel WP Cache") {
		t.Fatalf("cache block not stripped:\n%s", out)
	}
	if !strings.Contains(out, "DB_NAME") || !strings.Contains(out, "wp-settings.php") {
		t.Fatalf("stripped too much:\n%s", out)
	}
	if StripYakouPanelCacheBlock(out) != out {
		t.Fatal("not idempotent")
	}
}
