package jabali

import (
	"yakoupanel.local/core/panel-api/internal/migrate"
	"yakoupanel.local/core/panel-api/internal/models"
)

func init() {
	migrate.Register(models.MigrationSourceYakouPanel, func() migrate.Discoverer {
		return New()
	})
}
