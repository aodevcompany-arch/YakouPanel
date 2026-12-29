# YakouPanel 2.1 — Performance & Reliability Engineering Baseline

**Status:** Engineering branch / implementation baseline  
**Product name:** YakouPanel  
**Branch:** yakoupanel-v2.1-performance-reliability  
**Production policy:** No in-place deployment until migration, rollback, and acceptance suites pass.

## 1. Product identity and compatibility

YakouPanel is the product and customer-facing brand. All customer-visible labels, URLs, service names, documentation, installer output, dashboards, emails, and release metadata must say **YakouPanel** (and **YakouGPS** where applicable).

The project is derived from an upstream hosting-panel codebase. Historic internal identifiers, database names, migration names, Go module paths, and compatibility paths may need to remain stable to avoid breaking existing installations. Do not perform a blind global rename of identifiers. Keep legacy identifiers only where required for compatibility; never expose the old brand as the product name.

## 2. Findings from the current release bundle and live-server evidence

The source archive was read from the connected GitHub repository, from the published YakouPanel-V2.0-Unified-Native-RC1.zip bundle and its embedded source.tar.gz.

Observed facts:

1. The outer RELEASE.json labels the bundle as YakouPanel 2.0 RC1 / core 1.5.0-beta.1 and explicitly says it is a source release candidate without production certification.
2. The embedded source README identifies itself as YakouPanel WORLD 5.1.1 White Label & Reseller RC, and records upstream base commit bb9534cec01170e4ce48315c1586f6b9d6d98644.
3. The production server reports the installed panel binary as 1.2.0-beta.1, with a modified local VCS build. Its release marker says core 1.5.0-beta.1. These version identities must be reconciled before upgrade.
4. The outer install.sh is a **fresh-isolated-VPS installer**. It rejects existing Yakou/Jabali paths and occupied services. upgrade-plan.sh explicitly says there is no automatic in-place core upgrade. It is unsafe to treat this installer as the production update mechanism.
5. PrestaShop is pinned in the source to 8.2.0. A dedicated end-to-end PrestaShop installation test is not present in the extracted source tree.
6. YakouGPS API routes currently cover hosting-account self-service registration, administrator listing/eligibility, approval, and revocation. They do not provide a complete hosting-panel-owned device/geofence/fleet-management API surface. The tenant worker provisions isolated, non-administrator Traccar accounts, but the complete hosting-account experience needs explicit end-to-end testing.
7. The source uses a fixed-function Traccar provisioning worker and a separate native GPS UI bundle. Their contract, tenant identity mapping, session lifecycle, and customer navigation must be tested together—not as separate services.
8. The current live server has no configured backup destinations or schedules. Backup code existing in the application is not the same as a working, tested backup policy.
9. The live server's webmail/mail hostnames do not match the requested product URLs. Current Nginx and certificates still reference mail.panel.boxed.website; webmail.boxed.website is not a configured Nginx virtual host with a matching certificate.
10. The live public DNS checks returned no MX/TXT answers for boxed.website; DNS, mail-domain registration, TLS, SMTP relay, and delivery must be treated as one acceptance chain.

These are verified observations or gaps in evidence, not claims that every related code path is defective.

## 3. Release architecture

Use a staged release with these lanes:

- **Build lane:** extract and validate the exact embedded source snapshot; build Go services and both React frontends; run unit, migration, security, and integration tests.
- **Staging lane:** install to a disposable Ubuntu 24.04/Debian 13 VM with the same module profile; run browser and real protocol acceptance tests.
- **Upgrade lane:** snapshot/backup first; run preflight and compatibility checks; apply versioned DB migrations; reconcile services; verify; retain rollback artifacts.
- **Production lane:** deploy only a signed, checksum-verified immutable release. Do not build from a mutable branch on the production server.

One authoritative release manifest must supply product version, core version, source commit, build timestamp, schema range, artifact checksums, supported OS versions, and upgrade compatibility. The binary version, UI version, GPS bundle version, release marker, and package metadata must agree.

## 4. Workstreams and acceptance criteria

### A. PHP runtime and application installer reliability

- Inventory supported PHP versions and extensions by OS/package.
- Resolve the PHP version from the hosting account/domain's configured version for both FPM and CLI.
- Ensure Composer, cron, shell PHP, and application installers use the same account-pinned PHP runtime.
- Add an application preflight contract: PHP version, required extensions, writable directories, database connectivity, memory/time limits, URL rewrite capability, and required system tools.
- Make installer jobs idempotent, tenant-owned, time-bounded, logged, and safe to retry. Secrets must not be placed in process arguments or logs.
- Pin application versions and cryptographic checksums; validate archive layout before extraction; prevent path traversal and partial installs.
- On failure, preserve a diagnostic report and clean only the installer-created partial state.

**Acceptance:** install PrestaShop, WordPress, Laravel, and WooCommerce on a main domain and a subdomain using each supported PHP version. Verify storefront/admin login, database operations, rewrites, static files, cron, upgrades, and permissions. A simple phpinfo page is not an application acceptance test.

### B. Domains, subdomains, DNS, and SSL

- Treat a subdomain of a tenant-owned verified parent as a child record by default, not a separate DNS zone requiring manual NS delegation.
- Keep explicit delegated child zones as an advanced option.
- Make domain creation a single state machine: ownership → DNS → vhost → PHP pool → ACME → live health check.
- Expose per-stage state and actionable failure reasons in the hosting UI.
- Reconcile Nginx, DNS, and certificates from the same desired-state record; never report success before all required stages converge.
- Support external DNS providers without pretending records were published by the local authoritative server.

**Acceptance:** create example.com, www.example.com, blog.example.com, and shop.example.com; verify public A/AAAA/CAA/TXT answers, ACME, HTTPS hostname validation, routing, PHP, and parent/child ownership isolation from two independent public resolvers.

### C. Mail and webmail

- Separate the panel hostname, primary mail domain, mail transport hostname, and webmail URL. Do not infer mail.<panel-host> where the operator has selected another primary mail domain.
- Provide a guided domain setup that validates MX, SPF, DKIM, DMARC, MTA-STS, TLS-RPT, autoconfig/autodiscover, PTR/rDNS, and provider-specific outbound transport.
- Support direct delivery only when the VPS provider permits it and the sending IP has correct rDNS and reputation; otherwise configure a tested authenticated smarthost (for example SES or another provider) over 587/465.
- Provision and renew the correct certificates for mail.boxed.website and webmail.boxed.website; keep IMAP/SMTP TLS names consistent with client configuration.
- Add outbound queue visibility, retry/error reporting, mail logs, per-domain deliverability status, aliases, forwarding, quotas, and abuse controls.

**Acceptance:** from an external mailbox, send to YakouPanel and receive; from YakouPanel send to at least Gmail and Outlook; test IMAP/SMTP authentication, TLS hostname validation, SPF/DKIM/DMARC alignment, bounce handling, queue retry, password reset, and webmail login.

### D. YakouGPS tenant integration

- Define one authoritative mapping from a YakouPanel tenant ID to one non-admin Traccar user ID. Never trust a tenant-supplied Traccar ID.
- Add server-side APIs scoped to the authenticated hosting tenant for devices, positions, trips, stops, events, geofences, reports, and account preferences.
- The tenant must never receive the Traccar administrator credential, global API token, or cross-tenant queries.
- Add device assignment/creation limits, command permissions, audit logging, and explicit suspend/revoke behavior.
- Offer a consistent entry point in the hosting account: dashboard, live map, device manager, geofence manager, reports, and alerts. Use secure SSO or a narrowly scoped session exchange rather than storing Traccar administrator credentials in the browser.
- Test the native GPS bundle against the exact deployed Traccar version and migrations.

**Acceptance:** create two hosting tenants; provision one GPS account each; assign devices to each; prove that tenant A cannot list, read, command, locate, export, or infer tenant B's devices; verify suspend/revoke immediately removes access while retaining the intended audit/history policy.

### E. Performance and resource isolation

- Establish measured baselines: p50/p95 TTFB, PHP queue time, FPM active/idle workers, CPU, RSS, database slow queries, Redis hit rate, cache HIT/MISS/BYPASS, and Nginx error rates.
- Keep PHP-FPM tuning package-gated and clamp all user values server-side.
- Enable OPcache with validated per-version settings; provide per-account PHP profiles with RAM budgets and safe limits.
- Provide FastCGI microcache only for safe public responses. Bypass POST, authenticated requests, session/cart/checkout/account pages, authorization headers, unsafe query strings, and responses with private/no-store/Vary semantics.
- Use Redis ACL identities and key namespaces per tenant. Never grant tenant access to privileged service sockets or shared keys.
- Configure static asset caching, compression, HTTP/2/3 where supported, database buffers, connection limits, and slow-request tracing.
- Performance changes must be measurable and reversible; do not increase all worker counts globally.

**Acceptance:** run repeatable load tests with concurrent PHP sites and e-commerce sessions; prove cache correctness (no cross-user/session/cart leakage), tenant isolation, bounded memory, no OOM kills, and documented p50/p95 improvement against the baseline.

### F. Backup, restore, security, and operability

- Require at least one off-host backup destination and a tested repository before marking backup as ready.
- Support scheduled full/incremental snapshots, retention, encryption, integrity checks, alerting, and per-account restore.
- Provide a restore drill for site files, database, mail, DNS configuration, and GPS metadata.
- Add upgrade preflight, automatic config/database backup, health gates, rollback, and a persistent change journal.
- Verify CrowdSec bouncer enforcement, firewall rules, TLS policy, least-privilege service accounts, audit events, and tenant boundaries.
- Never expose secrets in status output, logs, CLI arguments, or generated reports.

**Acceptance:** restore one tenant into staging from an off-host snapshot and verify site, database, email, DNS, and ownership; simulate a failed upgrade and prove rollback restores the previous working version.

## 5. Required release gates

A YakouPanel 2.1 release is **not production-ready** until all gates pass:

1. Source archive, manifest, binary, UI bundle, and GPS bundle identify the same release/commit.
2. Full backend/frontend build and all automated tests pass from a clean workspace.
3. Migration tests pass from the currently deployed schema and from the previous supported release.
4. Fresh install and in-place upgrade both pass on disposable staging VPS snapshots.
5. Browser E2E passes for admin and tenant accounts.
6. PrestaShop and the other required apps pass real install-and-browse tests.
7. Public DNS and mail delivery tests pass from outside the VPS.
8. GPS tenant-isolation and device-management tests pass with at least two tenants.
9. Load, cache-safety, and resource-isolation tests pass.
10. Backup and restore drill passes; rollback procedure is executed at least once.

## 6. Non-goals for the first 2.1 release

Do not claim parity with every cPanel feature in a single release. Prioritize reliable shared hosting fundamentals first: domains/subdomains, PHP, databases, apps, SSL, email, backups, security, and performance. Add reseller/billing/migration breadth only after those foundations pass acceptance.

## 7. Operational rule

The current production VPS is not a test environment. Do not run the fresh-install script, overwrite binaries, rename service paths, change mail/DNS hostnames, or apply migrations there while the upgrade lane is under development. Use a disposable staging clone and preserve the current production data until the 2.1 upgrade has passed every required gate.
