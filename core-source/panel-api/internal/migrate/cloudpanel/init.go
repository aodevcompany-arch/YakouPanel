package cloudpanel

import (
	"yakoupanel.local/core/panel-api/internal/migrate"
	"yakoupanel.local/core/panel-api/internal/models"
)

func init() {
	migrate.Register(models.MigrationSourceCloudPanel, func() migrate.Discoverer {
		return New()
	})
}
