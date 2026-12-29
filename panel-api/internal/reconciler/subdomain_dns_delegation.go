package reconciler

import (
	"context"
	"fmt"
	"net"
	"strings"
	"time"

	"yakoupanel.local/core/panel-api/internal/dnscompile"
	"yakoupanel.local/core/panel-api/internal/ids"
	"yakoupanel.local/core/panel-api/internal/models"
)

const subdomainDelegationManagedBy = dnscompile.ManagedBySubdomainDelegation

// reconcileSubdomainDelegations makes a panel-hosted parent zone delegate each
// active, verified, direct child zone to the server's configured nameservers.
// The delegation rows are persisted as managed DNS records so they are visible
// in the DNS UI, are immutable to tenants, participate in the ordinary zone
// hash, and disappear when the child zone is disabled or deleted.
//
// External parent DNS is deliberately not edited: when the parent has
// DNSDisabled=true this function is never called for its zone, and the
// customer must add the NS delegation at the external DNS provider.
func (r *Reconciler) reconcileSubdomainDelegations(
	ctx context.Context,
	parent *models.Domain,
	zone *models.DNSZone,
	existing []models.DNSRecord,
	srv *models.ServerSettings,
) ([]models.DNSRecord, error) {
	if parent == nil || zone == nil || r.domains == nil || r.dnsZones == nil || r.dnsRecords == nil {
		return existing, nil
	}
	// DNS disabled globally is an operational pause, not a desired-state
	// change. Preserve current delegation rows so they return unchanged when
	// the DNS module is enabled again.
	if srv == nil || !srv.DNSEnabled {
		return existing, nil
	}

	children, err := r.domains.FindStrictSubdomains(ctx, parent.Name)
	if err != nil {
		return nil, fmt.Errorf("list child domains of %s: %w", parent.Name, err)
	}

	direct := make([]models.Domain, 0, len(children))
	domainIDs := make([]string, 0, len(children))
	for i := range children {
		child := children[i]
		if child.DNSDisabled || ownershipPending(&child) || !isDirectSubdomainName(child.Name, parent.Name) || !subdomainDelegationAllowed(parent, &child) {
			continue
		}
		direct = append(direct, child)
		domainIDs = append(domainIDs, child.ID)
	}

	enabledZones := make(map[string]bool, len(domainIDs))
	if len(domainIDs) > 0 {
		zones, err := r.dnsZones.FindByDomainIDs(ctx, domainIDs)
		if err != nil {
			return nil, fmt.Errorf("list child DNS zones of %s: %w", parent.Name, err)
		}
		for _, childZone := range zones {
			if childZone.IsEnabled {
				enabledZones[childZone.DomainID] = true
			}
		}
	}

	eligible := make([]models.Domain, 0, len(direct))
	for i := range direct {
		if enabledZones[direct[i].ID] {
			eligible = append(eligible, direct[i])
		}
	}
	desired := desiredSubdomainDelegationRecords(parent.Name, eligible, existing, srv)

	want := make(map[string]models.DNSRecord, len(desired))
	for _, rec := range desired {
		want[subdomainDelegationKey(rec.Name, rec.Type, rec.Content)] = rec
	}

	changed := false

	// First remove stale or duplicate generated rows. Manual rows are never
	// touched; desiredSubdomainDelegationRecords excludes any owner name that
	// already has a manual NS or conflicting data record.
	have := make(map[string]models.DNSRecord, len(desired))
	for _, old := range existing {
		if managedBy(old) != subdomainDelegationManagedBy {
			continue
		}
		key := subdomainDelegationKey(old.Name, old.Type, old.Content)
		target, ok := want[key]
		if !ok {
			if err := r.dnsRecords.Delete(ctx, old.ID); err != nil {
				return nil, fmt.Errorf("remove stale subdomain delegation %s %s: %w", old.Name, old.Content, err)
			}
			changed = true
			continue
		}
		if _, duplicate := have[key]; duplicate {
			if err := r.dnsRecords.Delete(ctx, old.ID); err != nil {
				return nil, fmt.Errorf("remove duplicate subdomain delegation %s %s: %w", old.Name, old.Content, err)
			}
			changed = true
			continue
		}
		// Converge harmless settings drift as well as the target. Keep the
		// original ID and CreatedAt so this is an update, not churn.
		old.Managed = true
		old.ManagedBy = stringPointer(subdomainDelegationManagedBy)
		old.TTL = target.TTL
		old.Priority = 0
		old.IsEnabled = true
		// Use an explicit comparison against the original row. (The copy is
		// retained in existing, so it is safe to compare with old values by
		// reloading from the slice.)
		original := old
		for i := range existing {
			if existing[i].ID == old.ID {
				original = existing[i]
				break
			}
		}
		if original.Managed != old.Managed || managedBy(original) != subdomainDelegationManagedBy ||
			original.TTL != old.TTL || original.Priority != old.Priority || !original.IsEnabled {
			old.UpdatedAt = time.Now().UTC()
			if err := r.dnsRecords.Update(ctx, &old); err != nil {
				return nil, fmt.Errorf("update subdomain delegation %s %s: %w", old.Name, old.Content, err)
			}
			changed = true
		}
		have[key] = old
	}

	// Create only rows not already represented by a managed record.
	now := time.Now().UTC()
	for key, target := range want {
		if _, ok := have[key]; ok {
			continue
		}
		target.ID = ids.NewULID()
		target.ZoneID = zone.ID
		target.CreatedAt = now
		target.UpdatedAt = now
		target.Managed = true
		target.ManagedBy = stringPointer(subdomainDelegationManagedBy)
		target.IsEnabled = true
		if err := r.dnsRecords.Create(ctx, &target); err != nil {
			return nil, fmt.Errorf("create subdomain delegation %s %s: %w", target.Name, target.Content, err)
		}
		changed = true
	}

	if !changed {
		return existing, nil
	}

	// Return the committed desired state so Compile sees exactly the rows
	// that will be stored and exposed in the DNS UI.
	updated, err := r.dnsRecords.ListByZoneID(ctx, zone.ID)
	if err != nil {
		return nil, fmt.Errorf("reload DNS records for %s after delegation reconcile: %w", parent.Name, err)
	}
	return updated, nil
}


// subdomainDelegationAllowed prevents the DNS reconciler from publishing
// a cross-tenant child delegation unless the verified parent owner explicitly
// enabled the same delegation policy enforced by domainops at domain creation.
func subdomainDelegationAllowed(parent, child *models.Domain) bool {
	if parent == nil || child == nil {
		return false
	}
	return parent.UserID == child.UserID || parent.AllowSubdomainDelegation
}

func desiredSubdomainDelegationRecords(
	parentName string,
	children []models.Domain,
	existing []models.DNSRecord,
	srv *models.ServerSettings,
) []models.DNSRecord {
	if srv == nil {
		return nil
	}
	parent := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(parentName), "."))
	if parent == "" {
		return nil
	}
	nsNames := make([]string, 0, 2)
	seenNS := make(map[string]bool, 2)
	for _, raw := range []string{srv.NS1Name, srv.NS2Name} {
		name := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(raw), "."))
		if name == "" || seenNS[name] {
			continue
		}
		if _, ok := normalizeDNSHost(name); !ok {
			continue
		}
		seenNS[name] = true
		nsNames = append(nsNames, name)
	}
	if len(nsNames) == 0 {
		return nil
	}

	manualNS := make(map[string]bool)
	blocked := make(map[string]bool)
	for _, rec := range existing {
		if !rec.IsEnabled || managedBy(rec) == subdomainDelegationManagedBy {
			continue
		}
		owner := subdomainRecordOwner(rec.Name, parent)
		switch strings.ToUpper(strings.TrimSpace(rec.Type)) {
		case "NS":
			manualNS[owner] = true
		case "DS":
			// DS records are compatible with a delegation at this owner.
		default:
			blocked[owner] = true
		}
	}

	ttl := models.EffectiveDNSTTL(srv)
	now := time.Now().UTC()
	out := make([]models.DNSRecord, 0, len(children)*len(nsNames))
	for _, child := range children {
		if child.DNSDisabled || ownershipPending(&child) {
			continue
		}
		name := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(child.Name), "."))
		suffix := "." + parent
		if !strings.HasSuffix(name, suffix) {
			continue
		}
		label := strings.TrimSuffix(name, suffix)
		// Only direct children belong in this parent's zone. A nested
		// grandchild is delegated by its immediate parent zone.
		if label == "" || strings.Contains(label, ".") {
			continue
		}
		if manualNS[name] || blocked[name] {
			continue
		}
		for _, ns := range nsNames {
			out = append(out, models.DNSRecord{
				Name:      label,
				Type:      "NS",
				Content:   ns,
				TTL:       ttl,
				Priority:  0,
				Managed:   true,
				ManagedBy: stringPointer(subdomainDelegationManagedBy),
				IsEnabled: true,
				CreatedAt: now,
				UpdatedAt: now,
			})
		}
	}
	return out
}

func isDirectSubdomainName(childName, parentName string) bool {
	child := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(childName), "."))
	parent := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(parentName), "."))
	if child == "" || parent == "" {
		return false
	}
	suffix := "." + parent
	if !strings.HasSuffix(child, suffix) {
		return false
	}
	label := strings.TrimSuffix(child, suffix)
	return label != "" && !strings.Contains(label, ".")
}

func subdomainRecordOwner(name, parent string) string {
	owner := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(name), "."))
	if owner == "" || owner == "@" {
		return parent
	}
	if owner == parent || strings.HasSuffix(owner, "."+parent) {
		return owner
	}
	return owner + "." + parent
}

func normalizeDNSHost(name string) (string, bool) {
	if name == "" || strings.ContainsAny(name, " /\\\t\r\n") {
		return "", false
	}
	// A nameserver target is a hostname, not an address literal.
	if net.ParseIP(name) != nil || strings.Contains(name, ":") {
		return "", false
	}
	labels := strings.Split(name, ".")
	if len(labels) < 2 {
		return "", false
	}
	for _, label := range labels {
		if label == "" || len(label) > 63 {
			return "", false
		}
		for _, c := range label {
			if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '-') {
				return "", false
			}
		}
		if label[0] == '-' || label[len(label)-1] == '-' {
			return "", false
		}
	}
	return name, len(name) <= 253
}

func subdomainDelegationKey(name, typ, content string) string {
	return strings.ToLower(strings.TrimSuffix(name, ".")) + "\x00" +
		strings.ToUpper(typ) + "\x00" + strings.ToLower(strings.TrimSuffix(content, "."))
}

func stringPointer(s string) *string { return &s }
