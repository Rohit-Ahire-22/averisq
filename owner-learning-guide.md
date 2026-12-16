# Owner Learning Guide

## Welcome to Averisq

Thank you for choosing Averisq for your API reliability and incident management needs. This guide will help you get started with the platform, understand its capabilities, and effectively manage your monitoring setup.

## Key Features

### API Monitoring
- Synthetic HTTP/HTTPS endpoint monitoring on durable schedules
- Configurable failure and recovery thresholds
- Historical uptime/latency analytics (30-day range)
- Data completeness reporting for historical samples

### Incident Lifecycle
- Automatic incident detection and aggregation
- WebSocket and email notification delivery
- Public status page publication
- Multi-tenant isolation and check-to-incident consistency

### Authentication & Accounts
- Argon2 password hashing
- HS256 JWT bearer auth
- Optional Google OIDC and GITHUB OAuth
- Process-restart-safe incident transitions

### SSRF Protection
- DNS resolution and target validation
- Private/loopback/metadata range validation
- IP pinning before HTTP requests
- Safe outbound check enforcement

## Getting Started

### Installation
1. Clone the repository
2. Configure environment variables (see `.env.example`)
3. Start PostgreSQL and the API service
4. Run `npx vitest run` to verify the test suite
5. Run `npx vite build` to confirm production build

### First Check setup
1. Add your first API monitor through the dashboard
2. Configure check intervals and thresholds
3. Set up notification preferences (email, WebSocket)
4. Verify the health endpoints respond correctly

## Administration

### User Management
- Account creation and onboarding
- Role-based access control
- Tenant isolation setup
- OAuth provider configuration

### Monitor Configuration
- Check template creation
- Threshold configuration
- Notification provider setup (SMTP, WebSocket)
- Public status page customization

### Integration Points
- Webhook endpoints for custom workflows
- Email notification providers (Gmail SMTP, custom providers)
- Tailscale funnel for public API exposure
- Docker Compose for production deployment

## Security Considerations

### SSRF Prevention
- All outbound targets are DNS-resolved and validated
- Private IP ranges (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16) are blocked
- Metadata service access (169.254.169.254) is prevented
- DNS pinning ensures IP consistency

### Authentication Security
- Passwords are hashed with Argon2
- JWT tokens use HS256 algorithm with configurable expiry
- OAuth flows use OIDC compliance
- Session tokens are process-restart-safe via PostgreSQL

### Data Safety
- Incident transitions are atomic in PostgreSQL
- Process restarts never drop incident transitions
- Multi-tenant data isolation is enforced at the database level
- Historical analytics explicitly report `data_complete` status

## Support

### Common Issues
- **Build errors**: Vite/Ox parser incompatibility with Tailwind CSS class names (see PHASE_3_PARSER_DIAGNOSTIC_REPORT.md)
- **Test failures**: Pre-existing parser issues, not application errors
- **OAuth configuration**: Verify redirect URIs and FRONTEND_BASE_URL
- **Database connectivity**: Ensure PostgreSQL is accessible via Docker Compose network

### Getting Help
- Review the CHANGELOG.md for recent changes
- Check the architecture documentation in docs/architecture.md
- Consult the deployment guides in docs/deployment.md
- Contact via the configured support channels

---
*Last updated: December 2026*
