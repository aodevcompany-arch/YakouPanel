package api

import (
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"yakoupanel.local/core/panel-api/internal/ginctx"
)

type resellerPlan struct {
	ID               string `json:"id"`
	Name             string `json:"name"`
	DiskQuotaMB      uint32 `json:"disk_quota_mb"`
	MemoryLimitMB    uint32 `json:"memory_limit_mb"`
	CPUQuotaPercent  uint32 `json:"cpu_quota_percent"`
	BandwidthQuotaMB uint32 `json:"bandwidth_quota_mb"`
	MaxDomains       uint32 `json:"max_domains"`
}
type resellerAction struct {
	ID         uint64  `json:"id"`
	ResellerID string  `json:"reseller_id"`
	ClientID   string  `json:"client_id"`
	Action     string  `json:"action"`
	PackageID  *string `json:"package_id"`
	Status     string  `json:"status"`
}
type resellerActionClient struct {
	ID        string
	Suspended bool
	PackageID *string
}

func validResellerAction(action string, pkg *string) bool {
	switch action {
	case "suspend", "unsuspend":
		return pkg == nil
	case "change_package":
		return pkg != nil && resellerID(*pkg)
	default:
		return false
	}
}
func resellerActionSatisfied(action string, pkg *string, u resellerActionClient) bool {
	switch action {
	case "suspend":
		return u.Suspended
	case "unsuspend":
		return !u.Suspended
	case "change_package":
		return pkg != nil && u.PackageID != nil && *pkg == *u.PackageID
	default:
		return false
	}
}

// Caller holds the reseller row lock. An empty restricted allowlist denies all new package requests.
func resellerPackageAllowed(tx *gorm.DB, r yakouReseller, pkg *string) error {
	if pkg == nil {
		if r.PackagesRestricted {
			return errResellerDenied
		}
		return nil
	}
	if !resellerID(*pkg) {
		return errResellerDenied
	}
	var n int64
	q := tx.Table("hosting_packages AS p").Where("p.id=? AND p.deleted_at IS NULL", *pkg)
	if r.PackagesRestricted {
		q = q.Where("EXISTS (SELECT 1 FROM yakou_reseller_packages m WHERE m.package_id=p.id AND m.reseller_id=?)", r.UserID)
	}
	if err := q.Count(&n).Error; err != nil {
		return err
	}
	if n != 1 {
		return errResellerDenied
	}
	return nil
}
func resellerPlanQuery(q *gorm.DB) *gorm.DB {
	return q.Table("hosting_packages AS p").Select("p.id,p.name,p.disk_quota_mb,p.memory_limit_mb,p.cpu_quota_percent,p.bandwidth_quota_mb,p.max_domains").Where("p.deleted_at IS NULL")
}
func resellerOwnedClient(tx *gorm.DB, reseller, client string) (resellerActionClient, error) {
	var u resellerActionClient
	// Lock ownership and current user state. No access to admins or nested resellers.
	e := tx.Raw("SELECT u.id,u.suspended,u.package_id FROM users u JOIN yakou_reseller_clients m ON m.client_id=u.id WHERE m.reseller_id=? AND u.id=? AND u.is_admin=0 AND NOT EXISTS (SELECT 1 FROM yakou_resellers r WHERE r.user_id=u.id) FOR UPDATE", reseller, client).Scan(&u).Error
	if e != nil {
		return u, e
	}
	if u.ID == "" {
		return u, errResellerDenied
	}
	return u, nil
}
func registerResellerPro(a, t *gin.RouterGroup, db *gorm.DB) {
	a.GET("/pro/plans", func(c *gin.Context) {
		plans := make([]resellerPlan, 0)
		if e := resellerPlanQuery(db.WithContext(c.Request.Context())).Order("p.name,p.id").Limit(500).Scan(&plans).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"plans": plans})
	})
	a.GET("/:id/policy", func(c *gin.Context) {
		id := c.Param("id")
		if !resellerID(id) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		q := db.WithContext(c.Request.Context())
		var r yakouReseller
		if e := q.Table("yakou_resellers").Where("user_id=?", id).Take(&r).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		ids := make([]string, 0)
		if e := q.Table("yakou_reseller_packages").Where("reseller_id=?", id).Pluck("package_id", &ids).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"restricted": r.PackagesRestricted, "package_ids": ids})
	})
	a.PUT("/:id/policy", func(c *gin.Context) {
		id := c.Param("id")
		var in struct {
			Restricted *bool    `json:"restricted"`
			PackageIDs []string `json:"package_ids"`
		}
		if !resellerID(id) || c.ShouldBindJSON(&in) != nil || in.Restricted == nil || len(in.PackageIDs) > 100 {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		seen := map[string]bool{}
		for _, p := range in.PackageIDs {
			if !resellerID(p) || seen[p] {
				c.JSON(400, gin.H{"error": "invalid_input"})
				return
			}
			seen[p] = true
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			// Editing a disabled reseller's policy is allowed, but never an admin's.
			var r yakouReseller
			if e := tx.Raw("SELECT r.user_id FROM yakou_resellers r JOIN users u ON u.id=r.user_id WHERE r.user_id=? AND u.is_admin=0 FOR UPDATE", id).Scan(&r).Error; e != nil {
				return e
			}
			if r.UserID == "" {
				return errResellerDenied
			}
			for _, p := range in.PackageIDs {
				if e := resellerPackageAllowed(tx, r, &p); e != nil {
					return e
				}
			}
			if e := tx.Exec("DELETE FROM yakou_reseller_packages WHERE reseller_id=?", id).Error; e != nil {
				return e
			}
			for _, p := range in.PackageIDs {
				if e := tx.Exec("INSERT INTO yakou_reseller_packages(reseller_id,package_id) VALUES(?,?)", id, p).Error; e != nil {
					return e
				}
			}
			return tx.Exec("UPDATE yakou_resellers SET packages_restricted=? WHERE user_id=?", *in.Restricted, id).Error
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
	t.GET("/pro/plans", func(c *gin.Context) {
		id := ginctx.Claims(c).UserID
		q := db.WithContext(c.Request.Context())
		var r yakouReseller
		if e := q.Table("yakou_resellers").Where("user_id=? AND enabled=1", id).Take(&r).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		p := make([]resellerPlan, 0)
		pq := resellerPlanQuery(q)
		// Unrestricted legacy mode does not expose the entire admin catalog.
		if r.PackagesRestricted {
			pq = pq.Where("EXISTS (SELECT 1 FROM yakou_reseller_packages m WHERE m.package_id=p.id AND m.reseller_id=?)", id)
		} else {
			pq = pq.Where("1=0")
		}
		if e := pq.Order("p.name,p.id").Limit(100).Scan(&p).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"plans": p, "restricted": r.PackagesRestricted})
	})
	a.GET("/pro/actions", func(c *gin.Context) {
		rows := make([]resellerAction, 0)
		if e := db.WithContext(c.Request.Context()).Table("yakou_reseller_actions").Order("CASE WHEN status='pending' THEN 0 ELSE 1 END,id DESC").Limit(500).Find(&rows).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"actions": rows})
	})
	t.GET("/pro/actions", func(c *gin.Context) {
		id := ginctx.Claims(c).UserID
		q := db.WithContext(c.Request.Context())
		var n int64
		if e := q.Table("yakou_resellers").Where("user_id=? AND enabled=1", id).Count(&n).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if n != 1 {
			c.JSON(403, gin.H{"error": "reseller_disabled"})
			return
		}
		rows := make([]resellerAction, 0)
		if e := q.Table("yakou_reseller_actions AS a").Select("a.*").Joins("JOIN yakou_reseller_clients m ON m.client_id=a.client_id AND m.reseller_id=a.reseller_id").Joins("JOIN users u ON u.id=a.client_id AND u.is_admin=0").Where("a.reseller_id=?", id).Order("CASE WHEN a.status='pending' THEN 0 ELSE 1 END,a.id DESC").Limit(200).Scan(&rows).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"actions": rows})
	})
	t.POST("/pro/actions", func(c *gin.Context) {
		id := ginctx.Claims(c).UserID
		var in struct {
			ClientID  string  `json:"client_id"`
			Action    string  `json:"action"`
			PackageID *string `json:"package_id"`
		}
		if c.ShouldBindJSON(&in) != nil || !resellerID(in.ClientID) || !validResellerAction(in.Action, in.PackageID) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			r, e := lockReseller(tx, id)
			if e != nil {
				return e
			}
			u, e := resellerOwnedClient(tx, id, in.ClientID)
			if e != nil {
				return e
			}
			if resellerActionSatisfied(in.Action, in.PackageID, u) {
				return errResellerDenied
			}
			if in.Action == "change_package" {
				if !r.PackagesRestricted {
					return errResellerDenied
				}
				if e := resellerPackageAllowed(tx, r, in.PackageID); e != nil {
					return e
				}
			}
			var n int64
			if e := tx.Table("yakou_reseller_actions").Where("reseller_id=? AND status='pending'", id).Count(&n).Error; e != nil {
				return e
			}
			if n >= 20 {
				return errResellerDenied
			}
			if e := tx.Table("yakou_reseller_actions").Where("reseller_id=? AND client_id=? AND status='pending'", id, in.ClientID).Count(&n).Error; e != nil {
				return e
			}
			if n > 0 {
				return errResellerDenied
			}
			return tx.Exec("INSERT INTO yakou_reseller_actions(reseller_id,client_id,action,package_id) VALUES(?,?,?,?)", id, in.ClientID, in.Action, in.PackageID).Error
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(201)
	})
	t.POST("/pro/actions/:id/cancel", func(c *gin.Context) {
		if !resellerRequestID(c.Param("id")) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		id := ginctx.Claims(c).UserID
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			if _, e := lockReseller(tx, id); e != nil {
				return e
			}
			v := tx.Exec("UPDATE yakou_reseller_actions SET status='cancelled',resolved_at=NOW(6) WHERE id=? AND reseller_id=? AND status='pending'", c.Param("id"), id)
			if v.Error != nil {
				return v.Error
			}
			if v.RowsAffected != 1 {
				return errResellerDenied
			}
			return nil
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
	a.POST("/pro/actions/:id/resolve", func(c *gin.Context) {
		var in struct {
			Decision string `json:"decision"`
		}
		if !resellerRequestID(c.Param("id")) || c.ShouldBindJSON(&in) != nil || (in.Decision != "completed" && in.Decision != "rejected") {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			var row resellerAction
			if e := tx.Table("yakou_reseller_actions").Where("id=? AND status='pending'", c.Param("id")).Take(&row).Error; e != nil {
				return e
			}
			if in.Decision == "completed" {
				r, e := lockReseller(tx, row.ResellerID)
				if e != nil {
					return e
				}
				u, e := resellerOwnedClient(tx, row.ResellerID, row.ClientID)
				if e != nil {
					return e
				}
				if !resellerActionSatisfied(row.Action, row.PackageID, u) {
					return errResellerDenied
				}
				if row.Action == "change_package" {
					if !r.PackagesRestricted {
						return errResellerDenied
					}
					if e := resellerPackageAllowed(tx, r, row.PackageID); e != nil {
						return e
					}
				}
			}
			v := tx.Exec("UPDATE yakou_reseller_actions SET status=?,resolved_at=NOW(6) WHERE id=? AND status='pending'", in.Decision, row.ID)
			if v.Error != nil {
				return v.Error
			}
			if v.RowsAffected != 1 {
				return errResellerDenied
			}
			return nil
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
}
