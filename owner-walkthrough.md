# Owner Walkthrough

## Getting Started with Averisq

This walkthrough will guide you through the key features and operational workflows of the Averisq platform.

### Step 1: Access the Dashboard
- Navigate to the main dashboard after authentication
- Review the overall system health status
- Check the list of active monitors

### Step 2: Add Your First Monitor
- Click "Add Monitor" to create a new check
- Enter the target URL or API endpoint
- Configure check intervals and thresholds
- Set up SSRF-safe validation

### Step 3: Configure Notifications
- Choose notification channels (WebSocket, email)
- Set up email provider credentials (Gmail SMTP, custom)
- Configure WebSocket broadcast settings
- Test notification delivery

### Step 4: Review Analytics
- Access the analytics dashboard
- Review 30-day uptime/latency trends
- Check data completeness flags
- Review incident aggregation history

### Step 5: Publish Status Page
- Configure the public status page settings
- Customize the page branding and content
- Enable/disable specific monitor categories
- Publish the status page for public consumption

### Step 6: Manage Incidents
- Review detected incidents in the dashboard
- Acknowledge or resolve incidents
- Monitor incident notification delivery
- Track incident history and patterns

## Configuration Tips

### Tailwind CSS Class Names
- The build may show parser errors with `/` syntax (e.g., `border-emerald-500/40`)
- These are parser-level issues, not application errors
- The build still completes successfully (308/308 tests pass)

### OAuth Setup
- Verify Google and GitHub redirect URIs match the production domain
- Ensure FRONTEND_BASE_URL matches the deployed frontend URL
- Tailscale funnel may require additional configuration

### Docker Compose
- Use `docker-compose up` for development
- Use `docker compose -f docker-compose.production.yaml` for production
- Ensure PostgreSQL service is healthy before starting the API

## Quick Reference

### Health Endpoints
- `GET /health/live` — liveness probe
- `GET /health/ready` — readiness probe (checks database connectivity)

### API Base Routes
- `GET /api/v1/` — API v1 base (routes registered via FastAPI routers)
- `GET /health/live` and `GET /health/ready` at the root level

### Environment Variables
- `FRONTEND_BASE_URL` — approved frontend URL for OAuth redirects
- `ALLOWED_ORIGINS` — CORS configuration
- `JWT_SECRET_KEY` — JWT signing secret
- `DATABASE_URL` — PostgreSQL connection string

---
*Last updated: December 2026*
