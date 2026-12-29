<?php
/**
 * Plugin Name: YakouPanel Cache — Advanced Cache Drop-in
 * Description: Redis-backed full-page cache for the yakoupanel panel. Installed by the YakouPanel Cache plugin; do not edit by hand.
 * Version: 1.0.0
 *
 * Copied to wp-content/advanced-cache.php. WordPress includes this only when
 * the WP_CACHE constant is true (wp-config.php). It runs before the rest of
 * WordPress, so it must be self-locating and must never fatal: any problem
 * just means the page is generated normally.
 *
 * @package YakouPanel_Cache
 */

defined( 'ABSPATH' ) || exit;

// advanced-cache must not interfere with the installer or CLI.
if ( ( defined( 'WP_INSTALLING' ) && WP_INSTALLING ) || ( defined( 'WP_CLI' ) && WP_CLI ) ) {
	return;
}

if ( ! defined( 'YAKOUPANEL_CACHE_PLUGIN_DIR' ) ) {
	// A drop-in lives in wp-content/, not in the plugin, so it cannot resolve
	// the plugin path with plugin_dir_path( __FILE__ ). The plugin stamps the
	// absolute path into the placeholder below at install; the only fallback is
	// the canonical WP_PLUGIN_DIR for a manual install under the standard slug.
	$yakoupanel_cache_stamped = '__YAKOUPANEL_CACHE_PLUGIN_DIR__';
	if ( 0 !== strpos( $yakoupanel_cache_stamped, '__YAKOUPANEL' ) && is_dir( $yakoupanel_cache_stamped ) ) {
		define( 'YAKOUPANEL_CACHE_PLUGIN_DIR', $yakoupanel_cache_stamped );
	} elseif ( defined( 'WP_PLUGIN_DIR' ) && is_dir( WP_PLUGIN_DIR . '/yakoupanel-cache' ) ) {
		define( 'YAKOUPANEL_CACHE_PLUGIN_DIR', WP_PLUGIN_DIR . '/yakoupanel-cache' );
	} else {
		define( 'YAKOUPANEL_CACHE_PLUGIN_DIR', '' );
	}
}

if ( '' === YAKOUPANEL_CACHE_PLUGIN_DIR ) {
	return;
}

$yakoupanel_cache_page_engine = YAKOUPANEL_CACHE_PLUGIN_DIR . '/includes/class-page-cache.php';
if ( ! is_readable( $yakoupanel_cache_page_engine ) ) {
	return;
}

require_once YAKOUPANEL_CACHE_PLUGIN_DIR . '/includes/lib.php';
require_once $yakoupanel_cache_page_engine;

try {
	$yakoupanel_cache_page_cache = new YakouPanel_Cache_Page_Cache();
	$yakoupanel_cache_page_cache->run();
} catch ( \Throwable $e ) {
	// Never let the page cache take the site down.
	return;
}
