package api

import (
	"context"
	"testing"

	"yakoupanel.local/core/panel-api/internal/apps"
	"yakoupanel.local/core/panel-api/internal/models"
	"yakoupanel.local/core/panel-api/internal/repository"
)

type applicationPHPTestPools struct {
	repository.PHPPoolRepository
	pool    *models.PHPPool
	err     error
	userPools []models.PHPPool
	listErr error
}

func (p applicationPHPTestPools) FindByID(_ context.Context, _ string) (*models.PHPPool, error) {
	return p.pool, p.err
}

func (p applicationPHPTestPools) ListByUserID(_ context.Context, _ string) ([]models.PHPPool, error) {
	return p.userPools, p.listErr
}

func TestResolveApplicationPHPVersion(t *testing.T) {
	poolID := "pool-123"
	domain := &models.Domain{ID: "domain-1", UserID: "user-1", PHPPoolID: &poolID}
	descriptor := apps.App{
		Name: "prestashop", DisplayName: "PrestaShop",
		SupportedPHPVersions: []string{"8.1", "8.2", "8.3", "8.4", "8.5"},
	}

	t.Run("accepts supported domain pool", func(t *testing.T) {
		pools := applicationPHPTestPools{pool: &models.PHPPool{ID: poolID, UserID: "user-1", PHPVersion: "8.1"}}
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, domain, pools)
		if installErr != nil {
			t.Fatalf("unexpected install error: %+v", installErr)
		}
		if version != "8.1" {
			t.Fatalf("version = %q, want 8.1", version)
		}
	})

	t.Run("rejects unsupported domain pool", func(t *testing.T) {
		pools := applicationPHPTestPools{pool: &models.PHPPool{ID: poolID, UserID: "user-1", PHPVersion: "8.6"}}
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, domain, pools)
		if version != "" || installErr == nil || installErr.Code != "unsupported_php_version" || installErr.HTTPStatus != 409 {
			t.Fatalf("version=%q error=%+v; want unsupported_php_version/409", version, installErr)
		}
	})

	t.Run("requires an assigned PHP pool", func(t *testing.T) {
		d := *domain
		d.PHPPoolID = nil
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, &d, applicationPHPTestPools{})
		if version != "" || installErr == nil || installErr.Code != "php_pool_required" {
			t.Fatalf("version=%q error=%+v; want php_pool_required", version, installErr)
		}
	})

	t.Run("rejects a pool owned by another tenant", func(t *testing.T) {
		pools := applicationPHPTestPools{pool: &models.PHPPool{ID: poolID, UserID: "user-2", PHPVersion: "8.1"}}
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, domain, pools)
		if version != "" || installErr == nil || installErr.Code != "php_pool_not_owned" || installErr.HTTPStatus != 403 {
			t.Fatalf("version=%q error=%+v; want php_pool_not_owned/403", version, installErr)
		}
	})

	t.Run("handles deleted pool", func(t *testing.T) {
		pools := applicationPHPTestPools{err: repository.ErrNotFound}
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, domain, pools)
		if version != "" || installErr == nil || installErr.Code != "php_pool_not_found" {
			t.Fatalf("version=%q error=%+v; want php_pool_not_found", version, installErr)
		}
	})

	t.Run("fails closed when pool repository is unavailable", func(t *testing.T) {
		version, installErr := resolveApplicationPHPVersion(context.Background(), descriptor, domain, nil)
		if version != "" || installErr == nil || installErr.Code != "php_pool_unavailable" || installErr.HTTPStatus != 503 {
			t.Fatalf("version=%q error=%+v; want php_pool_unavailable/503", version, installErr)
		}
	})

	t.Run("does not restrict apps without a PHP allowlist", func(t *testing.T) {
		plain := apps.App{Name: "wordpress", DisplayName: "WordPress"}
		version, installErr := resolveApplicationPHPVersion(context.Background(), plain, domain, nil)
		if installErr != nil || version != "" {
			t.Fatalf("version=%q error=%+v; no allowlist should remain unrestricted", version, installErr)
		}
	})

}


func TestResolveApplicationPHPPoolSlug(t *testing.T) {
	poolID := "pool-assigned"
	domain := &models.Domain{ID: "domain-1", UserID: "user-1", PHPPoolID: &poolID}

	t.Run("default pool uses legacy username slug", func(t *testing.T) {
		pool := models.PHPPool{ID: poolID, UserID: "user-1", PHPVersion: "8.4"}
		pools := applicationPHPTestPools{pool: &pool, userPools: []models.PHPPool{pool}}
		slug, installErr := resolveApplicationPHPPoolSlug(context.Background(), domain, "alice", "8.4", pools)
		if installErr != nil {
			t.Fatalf("unexpected error: %+v", installErr)
		}
		if slug != "alice" {
			t.Fatalf("slug = %q, want alice", slug)
		}
	})

	t.Run("additional version pool uses versioned slug", func(t *testing.T) {
		defaultPool := models.PHPPool{ID: "pool-default", UserID: "user-1", PHPVersion: "8.1"}
		versionPool := models.PHPPool{ID: poolID, UserID: "user-1", PHPVersion: "8.5"}
		pools := applicationPHPTestPools{pool: &versionPool, userPools: []models.PHPPool{defaultPool, versionPool}}
		slug, installErr := resolveApplicationPHPPoolSlug(context.Background(), domain, "alice", "8.5", pools)
		if installErr != nil {
			t.Fatalf("unexpected error: %+v", installErr)
		}
		if slug != "alice-php8.5" {
			t.Fatalf("slug = %q, want alice-php8.5", slug)
		}
	})

	t.Run("does not accept a pool omitted from the owner's pool list", func(t *testing.T) {
		pool := models.PHPPool{ID: poolID, UserID: "user-1", PHPVersion: "8.5"}
		pools := applicationPHPTestPools{pool: &pool, userPools: []models.PHPPool{}}
		_, installErr := resolveApplicationPHPPoolSlug(context.Background(), domain, "alice", "8.5", pools)
		if installErr == nil || installErr.Code != "php_pool_not_found" {
			t.Fatalf("error = %+v, want php_pool_not_found", installErr)
		}
	})

	t.Run("rejects a pool from another tenant", func(t *testing.T) {
		pool := models.PHPPool{ID: poolID, UserID: "user-2", PHPVersion: "8.5"}
		pools := applicationPHPTestPools{pool: &pool, userPools: []models.PHPPool{pool}}
		_, installErr := resolveApplicationPHPPoolSlug(context.Background(), domain, "alice", "8.5", pools)
		if installErr == nil || installErr.Code != "php_pool_not_owned" {
			t.Fatalf("error = %+v, want php_pool_not_owned", installErr)
		}
	})
}
