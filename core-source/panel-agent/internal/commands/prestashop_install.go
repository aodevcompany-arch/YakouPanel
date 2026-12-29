package commands

import (
	"bytes"
	"archive/zip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"yakoupanel.local/core/agentwire"
)

type prestashopInstallReq struct {
	AppType        string `json:"app_type"`
	OSUser         string `json:"os_user"`
	Docroot        string `json:"docroot"`
	Subdirectory   string `json:"subdirectory"`
	SiteURL        string `json:"site_url"`
	PHPVersion     string `json:"php_version"`
	PoolSlug       string `json:"pool_slug"`
	UseWWW         bool   `json:"use_www"`
	DBName         string `json:"db_name"`
	DBUser         string `json:"db_user"`
	DBPassword     string `json:"db_password"`
	DBHost         string `json:"db_host"`
	SiteTitle      string `json:"site_title"`
	AdminEmail     string `json:"admin_email"`
	AdminPass      string `json:"admin_pass"`
	AdminFirstName string `json:"admin_first_name"`
	AdminLastName  string `json:"admin_last_name"`
	Country        string `json:"country"`
	Language       string `json:"language"`
}

type prestashopInstallResp struct {
	Version string `json:"version"`
}

// prestashopVersion is the upstream PrestaShop release this build
// targets. Bump alongside prestashopOuterZipSHA256 when moving to a
// new release.
//
// PrestaShop ships an official Classic outer ZIP containing an inner
// prestashop.zip. The agent validates the pinned outer SHA-256, unpacks
// both layers, and invokes the CLI installer as the hosting tenant.
const (
	// PrestaShop 9.2.2 is the current tested Classic distribution.
	prestashopVersion             = "9.2.2"
	prestashopDistributionTag     = "9.2.2-7.0"
	prestashopMinimumPHPMemory    = int64(512 * 1024 * 1024)
	prestashopMaximumArchiveBytes = int64(256 * 1024 * 1024)
)

var prestashopOuterZipURL = "https://assets.prestashop3.com/dst/edition/corporate/" +
	prestashopDistributionTag + "/prestashop_edition_classic_version_" +
	prestashopDistributionTag + ".zip?source=yakoupanel"

// SHA-256 of the official PrestaShop Classic 9.2.2-7.0 archive.
// It was downloaded and structurally validated in the YakouPanel CI workflow.
const prestashopOuterZipSHA256 = "05bc1506ff79b280ee25c4f30e995521354d865042054ebb64235b916fc9ba6b"

// PrestaShop 9.2 supports PHP 8.1–8.5. The installer checks this in the
// tenant's pinned CLI runtime before touching the destination document root.
var prestashopSupportedPHPVersions = []string{"8.1", "8.2", "8.3", "8.4", "8.5"}

var prestashopRequiredPHPExtensions = []string{
	"curl", "dom", "fileinfo", "gd", "iconv", "intl", "json",
	"mbstring", "openssl", "pdo", "pdo_mysql", "simplexml", "zip",
}

// prestashopCountryPattern matches the two-letter ISO 3166-1 country
// codes PrestaShop's installer accepts (lowercase).
var prestashopCountryPattern = regexp.MustCompile(`^[a-z]{2}$`)

var prestashopLanguagePattern = regexp.MustCompile(`^[a-z]{2,3}(-[a-z0-9]{1,8})?$`)

type prestashopPHPInfo struct {
	Version         string   `json:"version"`
	Extensions      []string `json:"extensions"`
	AllowURLFopen   bool     `json:"allow_url_fopen"`
	MemoryLimitBytes int64   `json:"memory_limit_bytes"`
}

const prestashopPHPProbeScript = `$limit = trim((string) ini_get('memory_limit'));
$bytes = -1;
if ($limit !== '' && $limit !== '-1') {
    $unit = strtolower(substr($limit, -1));
    $number = (float) $limit;
    if ($unit === 'g') { $number *= 1024 * 1024 * 1024; }
    elseif ($unit === 'm') { $number *= 1024 * 1024; }
    elseif ($unit === 'k') { $number *= 1024; }
    $bytes = (int) $number;
}
echo json_encode([
    'version' => PHP_MAJOR_VERSION . '.' . PHP_MINOR_VERSION,
    'extensions' => array_map('strtolower', get_loaded_extensions()),
    'allow_url_fopen' => filter_var((string) ini_get('allow_url_fopen'), FILTER_VALIDATE_BOOLEAN),
    'memory_limit_bytes' => $bytes,
], JSON_UNESCAPED_SLASHES);
`

func isPrestaShopPHPVersionSupported(version string) bool {
	for _, supported := range prestashopSupportedPHPVersions {
		if version == supported {
			return true
		}
	}
	return false
}

func validatePrestaShopPHPInfo(info prestashopPHPInfo) error {
	if !isPrestaShopPHPVersionSupported(info.Version) {
		return fmt.Errorf("PrestaShop %s requires PHP 8.1–8.5; this hosting account's CLI runtime is PHP %s", prestashopVersion, info.Version)
	}

	loaded := make(map[string]bool, len(info.Extensions))
	for _, ext := range info.Extensions {
		loaded[strings.ToLower(ext)] = true
	}
	var missing []string
	for _, ext := range prestashopRequiredPHPExtensions {
		if !loaded[ext] {
			missing = append(missing, ext)
		}
	}
	if len(missing) > 0 {
		return fmt.Errorf("PrestaShop %s is missing required PHP extensions for CLI PHP %s: %s", prestashopVersion, info.Version, strings.Join(missing, ", "))
	}
	if !info.AllowURLFopen {
		return fmt.Errorf("PrestaShop %s requires allow_url_fopen=On for the hosting account's CLI PHP %s", prestashopVersion, info.Version)
	}
	if info.MemoryLimitBytes != -1 && info.MemoryLimitBytes < prestashopMinimumPHPMemory {
		return fmt.Errorf("PrestaShop %s requires PHP memory_limit of at least 512M; CLI PHP %s currently has %d bytes", prestashopVersion, info.Version, info.MemoryLimitBytes)
	}
	return nil
}

// preflightPrestaShopPHP runs under the tenant's pinned CLI PHP binary. This
// catches CLI/FPM version drift, missing extensions, and restrictive ini
// settings before the installer writes anything into the site's document root.
func preflightPrestaShopPHP(ctx context.Context, osUser, domainPHPVersion, poolSlug string) error {
	if !isPrestaShopPHPVersionSupported(domainPHPVersion) {
		return fmt.Errorf("PrestaShop %s requires PHP 8.1–8.5; this domain is assigned PHP %s", prestashopVersion, domainPHPVersion)
	}
	if !phpPoolSlugRegex.MatchString(poolSlug) || strings.Contains(poolSlug, "..") {
		return fmt.Errorf("invalid PHP-FPM pool identity for PrestaShop: %q", poolSlug)
	}

	phpCLI := "php" + domainPHPVersion
	if _, err := exec.LookPath(phpCLI); err != nil {
		return fmt.Errorf("PHP %s CLI is not installed; install that PHP version before installing PrestaShop", domainPHPVersion)
	}
	cmd := buildSystemdRunCmd(ctx, osUser, phpCLI, "-r", prestashopPHPProbeScript)
	out, err := runBoundedOutput(cmd, 0)
	if err != nil {
		return fmt.Errorf("probe domain PHP %s CLI: %w (output: %s)", domainPHPVersion, err, truncateStr(string(out), 512))
	}
	// systemd-run may emit a unit-status line before the tenant process's
	// stdout. Extract only the JSON object emitted by the fixed probe.
	start := bytes.IndexByte(out, '{')
	end := bytes.LastIndexByte(out, '}')
	if start < 0 || end < start {
		return fmt.Errorf("tenant PHP CLI probe returned no JSON (output: %s)", truncateStr(string(out), 512))
	}
	var info prestashopPHPInfo
	if err := json.Unmarshal(out[start:end+1], &info); err != nil {
		return fmt.Errorf("parse tenant PHP CLI probe: %w (output: %s)", err, truncateStr(string(out), 512))
	}
	if err := validatePrestaShopPHPInfoForVersion(info, domainPHPVersion); err != nil {
		return err
	}

	// The domain may use an additional versioned pool (e.g. alice-php8.5).
	// Validate the modules loaded by that exact PHP-FPM master, not just the
	// tenant's CLI SAPI, which can have a different extension set.
	fpmModules, err := phpFPMModules(ctx, domainPHPVersion, poolSlug)
	if err != nil {
		return fmt.Errorf("inspect PHP-FPM %s pool %s modules: %w", domainPHPVersion, poolSlug, err)
	}
	if err := validatePrestaShopFPMModules(fpmModules, domainPHPVersion); err != nil {
		return err
	}

	poolConfigPath := filepath.Join("/etc/php", domainPHPVersion, "fpm", "pool.d", "yakoupanel-"+poolSlug+".conf")
	poolConfig, err := os.ReadFile(poolConfigPath)
	if err != nil {
		return fmt.Errorf("read assigned PHP-FPM pool config %s: %w", poolConfigPath, err)
	}
	memoryValue, found := prestashopPoolMemoryLimit(string(poolConfig))
	if !found {
		memoryValue, err = readPrestaShopFPMIniMemoryLimit(ctx, domainPHPVersion, poolSlug)
		if err != nil {
			return fmt.Errorf("read PHP-FPM %s memory_limit: %w", domainPHPVersion, err)
		}
	}
	if err := validatePrestaShopMemoryLimit(memoryValue, "PHP-FPM "+domainPHPVersion); err != nil {
		return err
	}
	return nil
}

// validatePrestaShopFPMModules ensures the actual PHP-FPM binary loads every
// extension required by the pinned PrestaShop distribution.
func validatePrestaShopFPMModules(modules map[string]bool, version string) error {
	var missing []string
	for _, ext := range prestashopRequiredPHPExtensions {
		if !modules[strings.ToLower(ext)] {
			missing = append(missing, ext)
		}
	}
	if len(missing) != 0 {
		return fmt.Errorf("PrestaShop %s is missing required extensions in PHP-FPM %s: %s", prestashopVersion, version, strings.Join(missing, ", "))
	}
	return nil
}

var prestashopPoolMemoryDirectiveRE = regexp.MustCompile(`^\\s*php(_admin)?_value\\[memory_limit\\]\\s*=\\s*([^;\\s]+)`)

// prestashopPoolMemoryLimit returns the effective memory_limit directive from
// the rendered pool file. php_admin_value takes precedence over php_value,
// regardless of their relative line positions.
func prestashopPoolMemoryLimit(config string) (string, bool) {
	phpValue, adminValue := "", ""
	for _, line := range strings.Split(config, "\\n") {
		line = strings.TrimSpace(line)
		match := prestashopPoolMemoryDirectiveRE.FindStringSubmatch(line)
		if match == nil {
			continue
		}
		if match[1] == "_admin" {
			adminValue = match[2]
		} else {
			phpValue = match[2]
		}
	}
	if adminValue != "" {
		return adminValue, true
	}
	if phpValue != "" {
		return phpValue, true
	}
	return "", false
}

// readPrestaShopFPMIniMemoryLimit reads the FPM php.ini plus the version's FPM
// conf.d and pool-specific extension scan dir when the rendered pool does not
// override memory_limit.
func readPrestaShopFPMIniMemoryLimit(ctx context.Context, version, slug string) (string, error) {
	script := "echo (string) ini_get('memory_limit');"
	cmd := execCommandContext(ctx, "php"+version, "-c", filepath.Join("/etc/php", version, "fpm", "php.ini"), "-r", script)
	cmd.Env = append(cmd.Environ(), phpEffectiveEnv(version, slug))
	out, err := cmd.Output()
	if err != nil {
		return "", fmt.Errorf("php %s FPM ini probe failed: %w", version, err)
	}
	value := strings.TrimSpace(string(out))
	if value == "" {
		return "", fmt.Errorf("php %s FPM ini probe returned an empty memory_limit", version)
	}
	return value, nil
}

// parsePrestaShopMemoryLimit converts PHP's K/M/G memory notation to bytes.
// -1 is PHP's unlimited setting. Values are decimal-free, matching PHP ini sizes.
func parsePrestaShopMemoryLimit(value string) (int64, error) {
	value = strings.ToLower(strings.TrimSpace(value))
	if value == "-1" {
		return -1, nil
	}
	if value == "" {
		return 0, fmt.Errorf("memory_limit is empty")
	}
	multiplier := int64(1)
	last := value[len(value)-1]
	switch last {
	case 'k':
		multiplier = 1024
		value = value[:len(value)-1]
	case 'm':
		multiplier = 1024 * 1024
		value = value[:len(value)-1]
	case 'g':
		multiplier = 1024 * 1024 * 1024
		value = value[:len(value)-1]
	}
	n, err := strconv.ParseInt(value, 10, 64)
	if err != nil || n < 0 || n > (int64(^uint64(0)>>1))/multiplier {
		return 0, fmt.Errorf("invalid PHP memory_limit %q", value)
	}
	return n * multiplier, nil
}

func validatePrestaShopMemoryLimit(value, runtime string) error {
	bytes, err := parsePrestaShopMemoryLimit(value)
	if err != nil {
		return fmt.Errorf("cannot validate PrestaShop %s memory_limit for %s: %w", prestashopVersion, runtime, err)
	}
	if bytes != -1 && bytes < prestashopMinimumPHPMemory {
		return fmt.Errorf("PrestaShop %s requires memory_limit of at least 512M for %s; configured value is %s", prestashopVersion, runtime, value)
	}
	return nil
}

func computePrestaShopInstallPath(docroot, subdirectory string) (string, error) {
	if subdirectory == "" {
		return docroot, nil
	}
	return appInstallPath(docroot, subdirectory)
}

func downloadPrestaShopZip(ctx context.Context, dest string) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, prestashopOuterZipURL, nil)
	if err != nil {
		return fmt.Errorf("build request: %w", err)
	}
	req.Header.Set("User-Agent", userAgent)
	client := &http.Client{Timeout: 15 * time.Minute}
	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("download %s: %w", prestashopOuterZipURL, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("download %s: HTTP %d", prestashopOuterZipURL, resp.StatusCode)
	}
	out, err := os.Create(dest)
	if err != nil {
		return fmt.Errorf("create %s: %w", dest, err)
	}
	defer out.Close()
	written, err := io.Copy(out, io.LimitReader(resp.Body, prestashopMaximumArchiveBytes+1))
	if err != nil {
		return fmt.Errorf("write %s: %w", dest, err)
	}
	if written > prestashopMaximumArchiveBytes {
		return fmt.Errorf("official PrestaShop archive exceeds the %d MiB safety limit", prestashopMaximumArchiveBytes/(1024*1024))
	}
	return nil
}

func verifyPrestaShopSHA256(path string) error {
	if prestashopOuterZipSHA256 == "" {
		// Fail closed (GH security batch): an unpinned hash must never
		// silently accept arbitrary downloaded code.
		return fmt.Errorf("PrestaShop zip SHA-256 not pinned — refusing to install unverified code")
	}
	f, err := os.Open(path)
	if err != nil {
		return fmt.Errorf("open %s: %w", path, err)
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return fmt.Errorf("hash %s: %w", path, err)
	}
	got := hex.EncodeToString(h.Sum(nil))
	if !strings.EqualFold(got, prestashopOuterZipSHA256) {
		return fmt.Errorf("prestashop outer zip sha256 mismatch: got %s want %s", got, prestashopOuterZipSHA256)
	}
	return nil
}

// extractPrestaShopZip handles PrestaShop's double-zip distribution:
//  1. unzip outer.zip into staging/ → produces prestashop.zip + html
//  2. unzip staging/prestashop.zip → produces install/, modules/, etc.
//     landing directly at staging/prestashop/  (or directly at staging/
//     depending on the release; we handle both)
//  3. cp -a staging/<wherever>/. installPath/
func extractPrestaShopZip(ctx context.Context, osUser, outerZip, installPath, stagingDir string) error {
	if err := validatePrestaShopZipArchive(outerZip, []string{"prestashop.zip"}); err != nil {
		return fmt.Errorf("validate outer PrestaShop archive: %w", err)
	}
	cmd := buildSystemdRunCmd(ctx, osUser, "unzip", "-q", "-o", outerZip, "-d", stagingDir)
	if out, err := runBoundedOutput(cmd, 0); err != nil {
		return fmt.Errorf("unzip outer: %w (output: %s)", err, truncateStr(string(out), 512))
	}

	innerZip := filepath.Join(stagingDir, "prestashop.zip")
	innerInfo, err := os.Lstat(innerZip)
	if err != nil {
		return fmt.Errorf("inner prestashop.zip missing from outer archive: %w", err)
	}
	if !innerInfo.Mode().IsRegular() {
		return fmt.Errorf("inner prestashop.zip is not a regular file")
	}
	if err := validatePrestaShopZipArchive(innerZip, []string{
		"install/index_cli.php", "app", "classes", "config", "img", "modules",
	}); err != nil {
		return fmt.Errorf("validate inner PrestaShop archive: %w", err)
	}

	innerStage := filepath.Join(stagingDir, "inner")
	if err := execCommandContext(ctx, "mkdir", "-p", innerStage).Run(); err != nil {
		return fmt.Errorf("mkdir inner stage: %w", err)
	}
	if err := execCommandContext(ctx, "chown", osUser+":"+osUser, innerStage).Run(); err != nil {
		return fmt.Errorf("chown inner stage: %w", err)
	}

	cmd2 := buildSystemdRunCmd(ctx, osUser, "unzip", "-q", "-o", innerZip, "-d", innerStage)
	if out, err := runBoundedOutput(cmd2, 0); err != nil {
		return fmt.Errorf("unzip inner: %w (output: %s)", err, truncateStr(string(out), 512))
	}

	// Don't `rm -rf %s` here — stagingDir's parent (tmpDir) is mode 0755
	// root-owned, so the per-domain user can't delete entries from it.
	// Caller's `defer os.RemoveAll(tmpDir)` handles cleanup as root.
	mvCmd := buildSystemdRunCmd(ctx, osUser, "sh", "-c",
		fmt.Sprintf("cp -a %s/. %s/",
			shellQuote(innerStage), shellQuote(installPath)),
	)
	if out, err := runBoundedOutput(mvCmd, 0); err != nil {
		return fmt.Errorf("move prestashop contents: %w (output: %s)", err, truncateStr(string(out), 512))
	}
	return nil
}

// runPrestaShopCLIInstaller drives `php install/index_cli.php`. The
// installer reads its config from --flag=value pairs, materialises
// the schema, writes app/config/parameters.php, and creates the
// admin user in one shot. The DB and admin passwords are among those
// pairs, so they reach it through the PHP runner on stdin, never on a
// command line (php_script_run.go).
func runPrestaShopCLIInstaller(ctx context.Context, req prestashopInstallReq, installPath string) error {
	out, err := prestashopInstallRun(req, installPath).run(ctx)
	if err != nil {
		return fmt.Errorf("install/index_cli.php: %w (output: %s)", err, truncateStr(string(out), 1024))
	}
	return nil
}

// prestashopInstallRun is the install/index_cli.php run for req.
func prestashopInstallRun(req prestashopInstallReq, installPath string) phpScriptRun {
	dbHost := req.DBHost
	if dbHost == "" {
		dbHost = "localhost"
	}
	country := req.Country
	if country == "" {
		country = "us"
	}
	language := req.Language
	if language == "" {
		language = "en"
	}
	firstName := req.AdminFirstName
	if firstName == "" {
		firstName = "Site"
	}
	lastName := req.AdminLastName
	if lastName == "" {
		lastName = "Owner"
	}

	domain, baseURI, _ := parsePrestaShopSiteURL(req.SiteURL)

	return phpScriptRun{
		OSUser: req.OSUser,
		PHP:    "php" + req.PHPVersion,
		Script: filepath.Join(installPath, "install", "index_cli.php"),
		Args: []string{
			"--step=all",
			"--language=" + language,
			"--country=" + country,
			"--domain=" + domain,
			"--base_uri=" + baseURI,
			"--db_server=" + dbHost,
			"--db_name=" + req.DBName,
			"--db_user=" + req.DBUser,
			"--db_password=" + req.DBPassword,
			"--prefix=ps_",
			"--engine=InnoDB",
			"--name=" + req.SiteTitle,
			"--activity=10",
			"--firstname=" + firstName,
			"--lastname=" + lastName,
			"--password=" + req.AdminPass,
			"--email=" + req.AdminEmail,
			"--newsletter=0",
			"--send_email=0",
		},
		Dir: installPath,
	}
}

// removePrestaShopInstallDir deletes the install/ directory after
// install. PrestaShop's runtime won't load while it exists.
func removePrestaShopInstallDir(ctx context.Context, osUser, installPath string) error {
	cmd := buildSystemdRunCmd(ctx, osUser, "rm", "-rf", filepath.Join(installPath, "install"))
	out, err := runBoundedOutput(cmd, 0)
	if err != nil {
		return fmt.Errorf("rm install/: %w (output: %s)", err, truncateStr(string(out), 256))
	}
	return nil
}

func prestashopInstallHandler(ctx context.Context, params json.RawMessage) (any, error) {
	var req prestashopInstallReq
	if err := json.Unmarshal(params, &req); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: fmt.Sprintf("failed to parse params: %v", err)}
	}
	if req.OSUser == "" {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: "os_user is required"}
	}
	if req.Docroot == "" {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: "docroot is required"}
	}
	if req.DBName == "" || req.DBUser == "" || req.DBPassword == "" {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: "db_name, db_user, db_password are required"}
	}
	if req.SiteTitle == "" {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: "site_title is required"}
	}
	if req.AdminEmail == "" {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: "admin_email is required"}
	}
	if len(req.AdminPass) < 8 {
		return nil, &agentwire.AgentError{
			Code:    agentwire.CodeInvalidArgument,
			Message: "admin_pass must be at least 8 characters (PrestaShop minimum)",
		}
	}
	if req.Country != "" && !prestashopCountryPattern.MatchString(req.Country) {
		return nil, &agentwire.AgentError{
			Code:    agentwire.CodeInvalidArgument,
			Message: fmt.Sprintf("country %q must be a 2-letter ISO 3166-1 alpha-2 code", req.Country),
		}
	}
	if req.Language != "" && !prestashopLanguagePattern.MatchString(req.Language) {
		return nil, &agentwire.AgentError{
			Code:    agentwire.CodeInvalidArgument,
			Message: fmt.Sprintf("language %q does not match expected ISO-639 form", req.Language),
		}
	}
	if err := validateDocrootPath(req.OSUser, req.Docroot); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}
	installPath, err := computePrestaShopInstallPath(req.Docroot, req.Subdirectory)
	if err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}
	if _, _, err := parsePrestaShopSiteURL(req.SiteURL); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}
	if err := preflightPrestaShopPHP(ctx, req.OSUser, req.PHPVersion, req.PoolSlug); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}

	tmpDir, err := stagingMkdirTemp("prestashop-")
	if err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: fmt.Sprintf("staging mktemp: %v", err)}
	}
	defer os.RemoveAll(tmpDir)
	zipPath := filepath.Join(tmpDir, "prestashop_outer.zip")

	dlCtx, dlCancel := context.WithTimeout(ctx, 15*time.Minute)
	defer dlCancel()
	if err := downloadPrestaShopZip(dlCtx, zipPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}
	if err := verifyPrestaShopSHA256(zipPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}
	if err := os.Chmod(zipPath, 0o644); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: fmt.Sprintf("chmod zip: %v", err)}
	}

	stagingDir := filepath.Join(tmpDir, "stage")
	if err := os.MkdirAll(stagingDir, 0o755); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: fmt.Sprintf("mkdir staging: %v", err)}
	}
	if err := execCommandContext(ctx, "chown", "-R", req.OSUser+":"+req.OSUser, stagingDir).Run(); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: fmt.Sprintf("chown staging: %v", err)}
	}

	// Do not touch the site's document root until the official package has
	// downloaded, passed its pinned SHA-256 check, and both ZIP layers have
	// extracted successfully into the private staging directory. This keeps
	// the domain placeholder intact when CDN/network/archive failures occur.
	if err := assertSafeInstallPath(installPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}
	if req.Subdirectory != "" {
		mkdirCmd := buildSystemdRunCmd(ctx, req.OSUser, "mkdir", "-p", installPath)
		if out, err := runBoundedOutput(mkdirCmd, 0); err != nil {
			return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: fmt.Sprintf("mkdir %s: %v (output: %s)", installPath, err, truncateStr(string(out), 256))}
		}
	}
	if err := assertSafeInstallPath(installPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInvalidArgument, Message: err.Error()}
	}
	if err := extractPrestaShopZip(ctx, req.OSUser, zipPath, installPath, stagingDir); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}

	// Remove the domain placeholder only after all package files have been
	// copied successfully; a failed copy or archive extraction keeps it live.
	removePlaceholderIndex(ctx, installPath)

	// PrestaShop's installer wants 15-min budget on slower hosts —
	// the catalog seeding + sample image import is the long pole.
	installCtx, installCancel := context.WithTimeout(ctx, 15*time.Minute)
	defer installCancel()
	if err := runPrestaShopCLIInstaller(installCtx, req, installPath); err != nil {
		_ = execCommandContext(ctx, "rm", "-f", filepath.Join(installPath, "app", "config", "parameters.php")).Run()
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}
	if err := verifyPrestaShopInstallResult(installPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}

	if err := removePrestaShopInstallDir(ctx, req.OSUser, installPath); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}

	if err := normalizePermsToWwwData(ctx, installPath, req.OSUser); err != nil {
		return nil, &agentwire.AgentError{Code: agentwire.CodeInternal, Message: err.Error()}
	}

	return prestashopInstallResp{Version: prestashopVersion}, nil
}

func init() {
	RegisterAppInstaller("prestashop", prestashopInstallHandler)
}

 
// validatePrestaShopPHPInfoForVersion proves the tenant CLI resolves to the
// exact PHP version selected for the site's FPM pool.
func validatePrestaShopPHPInfoForVersion(info prestashopPHPInfo, domainPHPVersion string) error {
	if !isPrestaShopPHPVersionSupported(domainPHPVersion) {
		return fmt.Errorf("domain PHP %s is outside the PrestaShop %s supported range (8.1–8.5)", domainPHPVersion, prestashopVersion)
	}
	if info.Version != domainPHPVersion {
		return fmt.Errorf("domain is assigned PHP %s but its CLI command resolved to PHP %s; refusing a mismatched install", domainPHPVersion, info.Version)
	}
	return validatePrestaShopPHPInfo(info)
}

const (
	prestashopMaxArchiveEntries          = 100000
	prestashopMaxArchiveUncompressedSize = uint64(2 << 30)
)

// validatePrestaShopZipArchive checks every ZIP entry before extraction. It
// rejects traversal paths, symlinks, special files, duplicate paths, excessive
// entry counts, and archive bombs.
func validatePrestaShopZipArchive(archivePath string, required []string) error {
	zr, err := zip.OpenReader(archivePath)
	if err != nil {
		return fmt.Errorf("open ZIP archive %s: %w", archivePath, err)
	}
	defer zr.Close()

	if len(zr.File) == 0 || len(zr.File) > prestashopMaxArchiveEntries {
		return fmt.Errorf("ZIP archive has an invalid entry count: %d", len(zr.File))
	}

	seen := make(map[string]struct{}, len(zr.File))
	var total uint64
	for _, entry := range zr.File {
		name := entry.Name
		if name == "" || strings.Contains(name, "\\") || strings.HasPrefix(name, "/") {
			return fmt.Errorf("unsafe ZIP entry path %q", name)
		}
		for _, component := range strings.Split(name, "/") {
			if component == ".." || component == "." {
				return fmt.Errorf("ZIP entry escapes or aliases the extraction root: %q", name)
			}
		}
		clean := path.Clean(name)
		if clean == "" || clean == "." || clean == ".." || strings.HasPrefix(clean, "../") {
			return fmt.Errorf("unsafe ZIP entry path %q", name)
		}
		if _, duplicate := seen[clean]; duplicate {
			return fmt.Errorf("ZIP archive contains duplicate path %q", clean)
		}
		if entry.Mode()&os.ModeSymlink != 0 {
			return fmt.Errorf("ZIP archive contains a symlink: %q", name)
		}
		if !entry.Mode().IsRegular() && !entry.Mode().IsDir() {
			return fmt.Errorf("ZIP archive contains an unsupported special file: %q", name)
		}
		if entry.UncompressedSize64 > prestashopMaxArchiveUncompressedSize-total {
			return fmt.Errorf("ZIP archive expands beyond the 2 GiB safety limit")
		}
		total += entry.UncompressedSize64
		seen[clean] = struct{}{}
	}

	for _, requiredName := range required {
		clean := path.Clean(requiredName)
		if _, ok := seen[clean]; ok {
			continue
		}
		prefix := strings.TrimSuffix(clean, "/") + "/"
		found := false
		for candidate := range seen {
			if strings.HasPrefix(candidate, prefix) {
				found = true
				break
			}
		}
		if !found {
			return fmt.Errorf("ZIP archive is missing required entry %q", requiredName)
		}
	}
	return nil
}

// parsePrestaShopSiteURL validates the URL passed to PrestaShop's CLI
// installer and computes the exact host and base URI to register in the shop.
func parsePrestaShopSiteURL(raw string) (domain, baseURI string, err error) {
	u, parseErr := url.Parse(strings.TrimSpace(raw))
	if parseErr != nil {
		return "", "", fmt.Errorf("invalid PrestaShop site URL: %w", parseErr)
	}
	if u == nil || (u.Scheme != "https" && u.Scheme != "http") || u.Hostname() == "" {
		return "", "", fmt.Errorf("site_url must be a complete http:// or https:// URL")
	}
	if u.User != nil || u.Port() != "" || u.RawQuery != "" || u.Fragment != "" {
		return "", "", fmt.Errorf("site_url must not contain credentials, a port, query string, or fragment")
	}
	domain = strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
	if domain == "" || strings.ContainsAny(domain, " /\\") {
		return "", "", fmt.Errorf("site_url contains an invalid host name")
	}
	for _, label := range strings.Split(domain, ".") {
		if label == "" || len(label) > 63 || strings.HasPrefix(label, "-") || strings.HasSuffix(label, "-") {
			return "", "", fmt.Errorf("site_url contains an invalid host name")
		}
	}
	for _, segment := range strings.Split(u.Path, "/") {
		if segment == ".." {
			return "", "", fmt.Errorf("site_url path must not contain parent-directory segments")
		}
	}
	baseURI = path.Clean("/" + strings.TrimLeft(u.Path, "/"))
	if !strings.HasSuffix(baseURI, "/") {
		baseURI += "/"
	}
	return domain, baseURI, nil
}

// verifyPrestaShopInstallResult fails closed if the CLI reports success but
// has not created the storefront entry point and database configuration.
func verifyPrestaShopInstallResult(installPath string) error {
	for _, rel := range []string{"index.php", filepath.Join("app", "config", "parameters.php")} {
		full := filepath.Join(installPath, rel)
		info, err := os.Lstat(full)
		if err != nil {
			return fmt.Errorf("PrestaShop installer did not create %s: %w", rel, err)
		}
		if !info.Mode().IsRegular() || info.Size() == 0 {
			return fmt.Errorf("PrestaShop installer created an invalid %s", rel)
		}
	}
	return nil
}
