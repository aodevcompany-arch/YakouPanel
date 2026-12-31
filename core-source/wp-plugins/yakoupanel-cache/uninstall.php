<?php
/**
 * YakouPanel Cache — uninstall cleanup.
 *
 * Runs when the plugin is deleted from the WordPress admin. Removes drop-ins,
 * the generated config file, and the stored settings option. Cached data in
 * Redis is scoped to this site's prefix and expires under LRU; we also make a
 * best-effort prefix-scoped purge here (never FLUSHDB — DB 1 is shared).
 *
 * @package YakouPanel_Cache
 */

defined( 'WP_UNINSTALL_PLUGIN' ) || exit;

require_once __DIR__ . '/includes/lib.php';
require_once __DIR__ . '/includes/class-settings.php';
require_once __DIR__ . '/includes/class-dropin-manager.php';

// Best-effort: purge this site's keys from Redis.
$yakoupanel_cache_cfg    = YakouPanel_Cache_Config::load();
$yakoupanel_cache_client = new YakouPanel_Cache_Client( $yakoupanel_cache_cfg );
if ( $yakoupanel_cache_client->connect() ) {
	$yakoupanel_cache_client->delete_by_pattern( $yakoupanel_cache_cfg['prefix'] . '*' );
	$yakoupanel_cache_client->close();
}

// Remove drop-ins + generated config.
$yakoupanel_cache_mgr = new YakouPanel_Cache_Dropin_Manager( __DIR__ );
$yakoupanel_cache_mgr->remove();
YakouPanel_Cache_Settings::delete_config_file();

// Drop settings.
delete_option( YakouPanel_Cache_Settings::OPTION );
