# BikeFlow GitHub Actions Workflows

Comprehensive CI/CD, testing, security, and deployment automation for the BikeFlow project.

## 📋 Workflows Overview

### 1. **CI/CD Pipeline** (`ci-cd.yml`)
Main continuous integration workflow that runs on every push and pull request.

**Triggers:**
- Push to `main`, `refactor2`, or `develop` branches
- Pull requests to `main`, `refactor2`, or `develop` branches

**Jobs:**
- **Lint and Test**
  - Linting with Flake8 (Python syntax/style)
  - Format checking with Black
  - Type checking with mypy
  - Unit tests with pytest + coverage
  - Coverage report upload to Codecov
  
- **Build Docker Images**
  - Builds and pushes Docker images to GitHub Container Registry (GHCR)
  - Builds for all services:
    - Spark preprocessing (`Dockerfile`)
    - Agents worker (`Dockerfile.agent`)
    - API server (`Dockerfile.api`)
    - Dashboard (`Dockerfile.dashboard`)
  - Uses Docker layer caching for faster builds
  
- **Integration Tests**
  - Runs with Docker Compose (PostgreSQL + Kafka)
  - Tests full system interaction
  - Validates database connectivity and Kafka messaging
  
- **Security Scan**
  - Bandit for Python security issues
  - Safety for dependency vulnerabilities

**Artifacts:**
- Coverage report (HTML format)
- Security scan reports

---

### 2. **Release & Deploy** (`release-deploy.yml`)
Handles releases, Docker image publishing, and deployment to staging/production.

**Triggers:**
- Push to tags matching `v*` (e.g., `v1.0.0`)
- Manual workflow dispatch with environment selection

**Jobs:**
- **Create Release**
  - Creates GitHub Release from git tag
  - Generates changelog from commit history
  - Supports alpha/beta pre-release marking
  
- **Publish Images**
  - Publishes Docker images to GitHub Container Registry
  - Tags with version, branch, and commit SHA
  - Only publishes on tags or manual dispatch
  
- **Deploy to Staging**
  - Automated deployment to staging environment
  - Runs smoke tests to verify deployment
  - Posts comments on PRs
  - Requires `STAGING_DEPLOY_KEY`, `STAGING_HOST`, `STAGING_USER` secrets
  
- **Deploy to Production**
  - Requires manual approval (workflow dispatch)
  - Deployment concurrency control (prevents simultaneous deploys)
  - Health checks with retry logic
  - Slack notification support
  - Requires `PROD_DEPLOY_KEY`, `PROD_HOST`, `PROD_USER` secrets

**Required Secrets:**
```
STAGING_DEPLOY_KEY      # SSH private key for staging server
STAGING_HOST            # Staging server hostname/IP
STAGING_USER            # SSH username for staging
PROD_DEPLOY_KEY         # SSH private key for production server
PROD_HOST               # Production server hostname/IP
PROD_USER               # SSH username for production
SLACK_WEBHOOK           # Slack webhook URL for notifications
```

---

### 3. **Maintenance & Dependencies** (`maintenance.yml`)
Scheduled maintenance tasks running weekly.

**Triggers:**
- Schedule: Every Monday at 9 AM UTC
- Manual workflow dispatch

**Jobs:**
- **Update Dependencies**
  - Updates Python dependencies to latest compatible versions
  - Creates PR with updates if changes detected
  - Uses pip-tools for safe dependency resolution
  
- **Code Quality**
  - Auto-formats code with Black
  - Sorts imports with isort
  - Creates PR with formatting changes
  
- **Database Maintenance**
  - Runs PostgreSQL ANALYZE
  - Performs table reindexing if needed
  - Runs VACUUM to reclaim space
  - Only runs on `main` branch
  
- **Documentation Checks**
  - Verifies README.md exists and is not empty
  - Creates CHANGELOG.md if missing
  - Validates documentation quality
  
- **Performance Audit**
  - Analyzes code complexity with Radon
  - Calculates cyclomatic complexity
  - Generates maintainability index
  - Uploads complexity report
  
- **Stale Issue Cleanup**
  - Closes issues stale for 30+ days (after 7-day warning)
  - Closes PRs stale for 14+ days (after 7-day warning)
  - Removes stale labels when activity resumes

**Artifacts:**
- Complexity report
- Performance audit results

---

### 4. **Security & Compliance** (`security.yml`)
Comprehensive security and compliance scanning.

**Triggers:**
- Push to `main` or `refactor2` branches
- Pull requests to `main` branch
- Schedule: Weekly on Monday at 2 AM UTC
- Manual workflow dispatch

**Jobs:**
- **Dependency Scan**
  - Checks for known vulnerabilities using Safety
  - Runs pip-audit for comprehensive dependency audit
  - Posts findings on PR comments
  
- **Static Analysis**
  - Bandit for Python security issues
  - Semgrep for pattern-based code analysis
  - Identifies potential security vulnerabilities
  
- **Container Image Scanning**
  - Trivy for container vulnerability scanning
  - Scans all Docker images for HIGH/CRITICAL vulnerabilities
  - Builds images specifically for scanning
  
- **License Compliance**
  - Checks all dependencies for compatible licenses
  - Verifies compatibility with project license
  - Approves: BSD, MIT, Apache, GPL, ISC, MPL
  
- **Coverage Gate**
  - Runs pytest with coverage reporting
  - Enforces minimum 70% code coverage
  - Uploads to Codecov
  
- **Compliance Report**
  - Generates summary of all security checks
  - Provides recommended actions

**Artifacts:**
- Dependency scan reports (Safety, pip-audit)
- Bandit security report
- Semgrep analysis report
- Trivy container scan reports
- License compliance report
- Compliance summary

---

## 🔧 Setup & Configuration

### 1. Enable Workflows

Workflows are automatically enabled for GitHub Actions. No additional setup needed.

### 2. Configure Secrets

For Release/Deploy workflow, add these secrets to your GitHub repository:

**Settings → Secrets and variables → Actions → New repository secret**

```
STAGING_DEPLOY_KEY      # Private SSH key (base64 encoded or plain text)
STAGING_HOST            # e.g., staging.bikeflow.example.com
STAGING_USER            # e.g., deploy
PROD_DEPLOY_KEY         # Private SSH key
PROD_HOST               # e.g., bikeflow.example.com
PROD_USER               # e.g., deploy
SLACK_WEBHOOK           # https://hooks.slack.com/services/YOUR/WEBHOOK/URL
```

### 3. Configure GitHub Container Registry (GHCR)

Ensure your GitHub repository has permissions for GHCR:

```bash
# Login to GHCR with your GitHub token
docker login ghcr.io -u $GITHUB_USER -p $GITHUB_TOKEN

# Tag and push images manually (if needed)
docker tag bikeflow-api:latest ghcr.io/jevin-sutariya/BikeFlow/api-server:latest
docker push ghcr.io/jevin-sutariya/BikeFlow/api-server:latest
```

---

## 📊 Workflow Status Badge

Add this to your README.md to display CI/CD status:

```markdown
[![CI/CD Pipeline](https://github.com/jevin-sutariya/BikeFlow/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/jevin-sutariya/BikeFlow/actions/workflows/ci-cd.yml)
[![Security & Compliance](https://github.com/jevin-sutariya/BikeFlow/actions/workflows/security.yml/badge.svg)](https://github.com/jevin-sutariya/BikeFlow/actions/workflows/security.yml)
```

---

## 🚀 Usage Examples

### Create a Release

1. Create a git tag with semantic version:
   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```

2. GitHub Actions automatically:
   - Creates a GitHub Release
   - Builds and pushes Docker images to GHCR
   - Triggers staging deployment

### Deploy to Production

1. Go to **Actions** → **Release & Deploy**
2. Click **Run workflow**
3. Select **production** as environment
4. Confirm deployment

### View Test Coverage

1. Go to **Actions** → **CI/CD Pipeline**
2. Click on the latest workflow run
3. Download **coverage-report** artifact
4. Extract and open `htmlcov/index.html` in a browser

### View Security Reports

1. Go to **Actions** → **Security & Compliance**
2. Download artifacts:
   - `dependency-scan-reports/` - Safety and pip-audit findings
   - `static-analysis-reports/` - Bandit and Semgrep findings
   - `trivy-scan-reports/` - Container vulnerability scans
   - `license-report/` - Dependency license compliance

---

## 📝 Best Practices

### Pre-Commit Checks

Run these locally before pushing:

```bash
# Format code
black . --line-length=100
isort . --profile black

# Lint
flake8 . --max-line-length=100

# Type check
mypy agents/ coordinator/ database/ utils/ api/ --ignore-missing-imports

# Run tests
pytest tests/ -v
```

### Git Workflow

```bash
# Create feature branch
git checkout -b feature/my-feature

# Make changes and commit
git commit -m "feat: add new feature"

# Push and create PR (CI runs automatically)
git push origin feature/my-feature

# After review and approval, merge to main
# Rebase/squash if needed: git rebase main
# Push: git push origin feature/my-feature
```

### Version Tagging

Use semantic versioning:
- **Major** (1.0.0): Breaking changes
- **Minor** (0.1.0): New features (backward compatible)
- **Patch** (0.0.1): Bug fixes

```bash
# Release a new version
git tag v1.2.3
git push origin v1.2.3
```

---

## 🔍 Troubleshooting

### Workflow Fails at Docker Build

**Check:**
- Dockerfile syntax errors
- Missing base images
- Build context issues

**Solution:**
```bash
# Test locally
docker build -f Dockerfile.api -t bikeflow-api:test .
```

### Tests Failing in CI but Passing Locally

**Common causes:**
- Database connection issues
- Port conflicts
- Environment variable differences

**Solution:**
```bash
# Check environment variables in workflow logs
# Verify database connection string
# Run tests with same Python version: python 3.11
```

### GHCR Push Fails

**Check:**
- GitHub token has `write:packages` permission
- Repository settings allow package uploads

**Solution:**
```bash
# Re-authenticate with token
docker logout ghcr.io
docker login ghcr.io -u <USERNAME> -p <TOKEN>
```

### Deployment Fails

**Check:**
- Secrets are correctly configured
- Server is reachable via SSH
- Deployment key has correct permissions

**Solution:**
```bash
# Test SSH connection
ssh -i /path/to/key deploy@staging.example.com "echo OK"

# Check key permissions (should be 600)
chmod 600 ~/.ssh/id_rsa
```

---

## 📚 Additional Resources

- [GitHub Actions Documentation](https://docs.github.com/en/actions)
- [Workflow Syntax](https://docs.github.com/en/actions/using-workflows/workflow-syntax-for-github-actions)
- [Self-Hosted Runners](https://docs.github.com/en/actions/hosting-your-own-runners/about-self-hosted-runners)
- [Docker & GitHub Actions](https://docs.github.com/en/actions/publishing-packages/publishing-docker-images)

---

## 🎯 Next Steps

1. **Add Codecov integration** for coverage tracking
2. **Configure automatic deployments** with environment-specific secrets
3. **Add Slack notifications** for workflow status
4. **Set up GitHub Pages** for publishing reports
5. **Configure CODEOWNERS** to require reviews from specific teams

---

**Last Updated:** December 9, 2026
