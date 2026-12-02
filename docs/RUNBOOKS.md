# Averisq Runbooks

Operational procedures for common production tasks.

---

## Runbook: Deploy New Version

### Prerequisites
- PostgreSQL backup completed (`pg_dump`)
- All tests passing locally
- Environment variables configured for target

### Steps
1. **Build frontend**
   ```bash
   cd frontend && npm run build
   ```

2. **Run migrations**
   ```bash
   docker compose --profile tools run --rm migrate
   ```

3. **Deploy API**
   ```bash
   docker compose up -d --build api
   ```

4. **Verify health**
   ```bash
   curl -f https://your-domain/health/live
   curl -f https://your-domain/health/ready
   ```

5. **Smoke test**
   - Log in to UI
   - Create a monitor
   - Verify check executes (check `/health/ready` logs)
   - Verify WebSocket connects (notifications bell icon green)

### Rollback
```bash
docker compose down
# Restore previous image tag
docker compose up -d api
# If migration applied: restore DB from backup
```

---

## Runbook: Database Migration

### Before Migration
1. **Backup**: `pg_dump -Fc -d averisq_prod > backup_$(date +%Y%m%d_%H%M%S).dump`
2. **Verify**: `pg_restore --list backup_*.dump | head -20`
3. **Notify**: Inform team of maintenance window

### Execute Migration
```bash
cd backend
alembic upgrade head
```

### After Migration
1. Verify `alembic current` shows `e5c9a7b1d3f2` (or latest)
2. Run smoke tests
3. Monitor logs for errors: `docker compose logs -f api`

### Rollback Migration
```bash
# Only if migration is reversible (check downgrade() in revision)
alembic downgrade -1
# Or restore from backup:
pg_restore -d averisq_prod --clean --if-exists backup_*.dump
```

---

## Runbook: Retention Pruning Verification

### Daily Check (Automated via Logs)
```bash
# Check retention service logs
docker compose logs api | grep "RetentionService"
```

Expected: `Aggregated X days, advanced cursor to Y, pruned Z raw results`

### Manual Verification
```sql
-- Check cursor position
SELECT * FROM retention_state;

-- Verify raw results older than cutoff are pruned
SELECT COUNT(*) FROM monitor_results 
WHERE checked_at < NOW() - INTERVAL '30 days';

-- Verify daily stats exist
SELECT date, COUNT(*) FROM daily_monitor_stats 
GROUP BY date ORDER BY date DESC LIMIT 10;
```

### Troubleshooting
- **Cursor stuck**: Check `alembic current` - migration `9c4e7a1b2d60` (cursor bootstrap) must be applied
- **Pruning not running**: Verify `RETENTION_ENABLED=true` and `RETENTION_CRON="0 2 * * *"` (2 AM UTC)
- **Stats missing**: Check `daily_monitor_stats` insert trigger on `monitor_results`

---

## Runbook: WebSocket Connection Issues

### Symptoms
- Frontend shows "Connecting..." indefinitely
- Notification bell shows warning icon
- No real-time incident toasts

### Diagnosis
```bash
# Check WebSocket endpoint
curl -i -N -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: test" \
  https://your-domain/api/v1/notifications/ws

# Check API logs
docker compose logs api | grep -i "websocket\|notification"
```

### Common Fixes
1. **Proxy not forwarding WebSocket**: Ensure Nginx/Caddy has `proxy_websocket on` or equivalent
2. **TLS termination**: `VITE_WS_BASE_URL` must use `wss://` when frontend is HTTPS
3. **Cookie/auth issues**: Verify JWT token not expired; check `localStorage.averisq_token`
4. **Connection limits**: Default 10 connections/user, 200 global, 32 queue size

### Emergency: Restart Connection Manager
```bash
# Restart API (clears all WebSocket connections)
docker compose restart api
```

---

## Runbook: Notification Delivery Failures

### Symptoms
- Incident created but no email sent
- WebSocket toast shows but email not received
- `NotificationDelivery` records stuck in `PENDING`

### Diagnosis
```sql
-- Check stuck deliveries
SELECT * FROM notification_deliveries 
WHERE status IN ('PENDING', 'RETRY_SCHEDULED') 
AND next_retry_at < NOW();

-- Check dispatcher logs
docker compose logs api | grep -i "notification.*dispatch\|delivery"
```

### Common Fixes
1. **SMTP credentials**: Verify `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM_ADDRESS`
2. **Gmail limits**: Gmail SMTP has daily limits; check Google Workspace quotas
3. **Dispatcher disabled**: Ensure `NOTIFICATION_WORKER_ENABLED=true`
4. **Stale recovery**: Dispatcher recovers `RETRY_SCHEDULED` past due every run

### Manual Retry
```bash
# Trigger dispatcher run
docker compose exec api python -c "
from app.services.notification_dispatcher import NotificationDispatcher
from app.db.database import SessionLocal
d = NotificationDispatcher(SessionLocal, 'dry-run', 5)
d.run_once()
"
```

---

## Runbook: Incident Stuck OPEN

### Symptoms
- Incident shows OPEN in UI but monitor is healthy
- Recovery threshold met but incident not resolved

### Diagnosis
```sql
-- Check incident state
SELECT i.*, m.name as monitor_name 
FROM incidents i 
JOIN monitors m ON i.monitor_id = m.id 
WHERE i.status = 'OPEN';

-- Check latest result
SELECT * FROM monitor_results 
WHERE monitor_id = '<monitor_id>' 
ORDER BY checked_at DESC LIMIT 5;
```

### Common Causes
1. **Result processing lag**: `ResultProcessingWorker` not running or backlogged
2. **Watermark issue**: Monitor watermark not advancing (check `monitor_results` watermark column)
3. **Advisory lock stuck**: Previous evaluation crashed holding lock (locks auto-release on session end)

### Manual Resolution
```sql
-- Force resolve (use carefully)
UPDATE incidents SET status = 'RESOLVED', resolved_at = NOW() 
WHERE id = '<incident_id>' AND status = 'OPEN';

-- Create notification event
INSERT INTO notification_events (monitor_id, incident_id, event_type, created_at)
VALUES ('<monitor_id>', '<incident_id>', 'INCIDENT_RESOLVED', NOW());
```

---

## Runbook: Rate Limit False Positives

### Symptoms
- Legitimate users getting 429 responses
- Rate limit logs show same IP for different users

### Diagnosis
```bash
# Check rate limit logs
docker compose logs api | grep -i "rate.limit\|429"

# Verify proxy config
echo $TRUST_PROXY_HEADERS
echo $TRUSTED_PROXY_IPS
```

### Fix
1. **Set `TRUSTED_PROXY_IPS`** to your reverse proxy IP(s) (e.g., `10.0.0.0/8` for VPC, or specific LB IPs)
2. **Enable `TRUST_PROXY_HEADERS=true`**
3. **Verify `X-Forwarded-For` header** reaches API (check access logs)

---

## Runbook: Free-Tier Resource Monitoring

### Key Metrics to Watch
| Metric | Warning Threshold | Action |
|--------|-------------------|--------|
| DB connections | > 80% of max | Enable PgBouncer or reduce worker concurrency |
| Disk usage | > 70% | Run retention pruning, check log volume |
| Memory (API) | > 80% | Restart API, check for leaks |
| WebSocket connections | > 150/200 | Investigate connection leaks |

### Quick Checks
```bash
# DB connections
docker compose exec db psql -U averisq -c "SELECT count(*) FROM pg_stat_activity;"

# Disk
docker compose exec db df -h /var/lib/postgresql/data

# API memory
docker stats averisq-api --no-stream
```

---

## Runbook: Security Incident

### Suspected Compromise
1. **Rotate secrets immediately**: `JWT_SECRET_KEY`, OAuth client secrets, SMTP password
2. **Revoke all sessions**: `DELETE FROM user_sessions;` (or truncate if table exists)
3. **Check audit logs**: `docker compose logs api | grep -i "auth\|login\|oauth"`
4. **Review OAuth state table**: `SELECT * FROM oauth_states WHERE created_at > NOW() - INTERVAL '1 hour';`

### Vulnerability Disclosure
- Report to security@your-domain (configure in `backend/.env.example`)
- Follow coordinated disclosure timeline
- Patch and deploy within 24-48 hours for critical issues

---

## Runbook: Backup & Restore Test (Monthly)

### Execute
```bash
# 1. Create test backup
pg_dump -Fc -d averisq_prod > test_backup_$(date +%Y%m%d).dump

# 2. Create test database
createdb averisq_restore_test

# 3. Restore
pg_restore -d averisq_restore_test test_backup_*.dump

# 4. Verify
psql -d averisq_restore_test -c "SELECT count(*) FROM users;"
psql -d averisq_restore_test -c "SELECT count(*) FROM monitors;"
psql -d averisq_restore_test -c "SELECT * FROM alembic_version;"

# 5. Cleanup
dropdb averisq_restore_test
```

### Success Criteria
- Restore completes without errors
- Row counts match production (within expected delta)
- Migration version matches `alembic current` on prod

---

## Emergency Contacts

| Role | Contact | Escalation |
|------|---------|------------|
| Primary On-Call | [Name] / [Phone] | 15 min |
| Secondary On-Call | [Name] / [Phone] | 30 min |
| Database Admin | [Name] / [Phone] | 1 hour |
| Security Team | security@your-domain | Immediate |

---

## Useful Commands Reference

```bash
# View all logs
docker compose logs -f

# View API logs only
docker compose logs -f api

# Execute command in API container
docker compose exec api <command>

# Execute command in DB container
docker compose exec db psql -U averisq -d averisq

# Run backend tests in container
docker compose --profile tools run --rm migrate pytest --ignore=tests/test_retention_postgres.py --ignore=tests/test_oauth_races.py -q

# Check migration status
docker compose --profile tools run --rm migrate alembic current

# Generate new migration
docker compose --profile tools run --rm migrate alembic revision --autogenerate -m "description"
```