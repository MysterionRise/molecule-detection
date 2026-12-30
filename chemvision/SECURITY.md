# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

## Reporting a Vulnerability

We take security vulnerabilities seriously. If you discover a security issue, please report it responsibly.

### How to Report

1. **Do NOT** open a public GitHub issue for security vulnerabilities
2. Report it privately: on GitHub, open the **Security** tab and choose **Report a vulnerability**. If the button is not there, open an issue that asks for a private contact and says nothing about the flaw
3. Include detailed information about the vulnerability:
   - Type of vulnerability
   - Steps to reproduce
   - Potential impact
   - Suggested fix (if any)

### What to Expect

- **Acknowledgment**: Within 48 hours
- **Initial Assessment**: Within 5 business days
- **Resolution Timeline**: Depends on severity
  - Critical: Within 7 days
  - High: Within 14 days
  - Medium: Within 30 days
  - Low: Within 60 days

### After Reporting

1. We will investigate and validate the issue
2. We will work on a fix and coordinate disclosure
3. You will be credited in the security advisory (if desired)
4. A CVE may be requested for significant vulnerabilities

## Security Measures

### Code Security

- **Static Analysis**: Bandit SAST scanning for Python code
- **Dependency Scanning**: pip-audit (Python), pnpm audit (Node.js)
- **Secret Detection**: detect-secrets pre-commit hook
- **Type Safety**: mypy strict mode, TypeScript strict mode

### Container Security

- **Non-root User**: Both production containers run as an unprivileged user
- **Image Scanning**: Trivy scans both images in CI
- **Small Images**: python:3.11-slim and node:24-alpine, without pip, npm or yarn

### CI/CD Security

- **Automated Scans**: Security scans on every pull request, on every push to `master`, and weekly; findings fail the run
- **Dependency Updates**: Dependabot configured for all ecosystems
- **Locked Dependencies**: `uv.lock` and `pnpm-lock.yaml` are used in CI and in the images

`master` is not a protected branch yet, so GitHub does not require these checks before a merge.

### Application Security

- **CORS Configuration**: Strict origin validation
- **Input Validation**: Pydantic v2 with strict type coercion
- **Error Handling**: No sensitive information in error responses
- **Correlation IDs**: Request tracing without exposing internals
- **Isolated Engines**: Names are read in one child process and written in another, each with a limit on time, on the size of the molecule and on the memory of Java

## Security Best Practices for Contributors

1. **Never commit secrets**
   - Use environment variables
   - Check `.gitignore` for sensitive files
   - Use detect-secrets pre-commit hook

2. **Validate all inputs**
   - Use Pydantic models for API inputs
   - Use Zod schemas for frontend forms
   - Sanitize file uploads

3. **Keep dependencies updated**
   - Review Dependabot PRs promptly
   - Check security advisories

4. **Follow least privilege**
   - Minimal permissions in Docker
   - Scoped API keys and tokens

## Known Security Considerations

### Now

- Image upload endpoint accepts files up to 10MB
- No authentication/authorization
- CORS allows localhost origins only
- Image uploads are limited to 10 requests a minute per client; the other endpoints are not limited yet. Someone who sends slow names or structures on purpose can keep the engines busy: one structure can take more than 10 seconds

### Later

- Add authentication (JWT/OAuth)
- Limit the rate of every endpoint
- Add audit logging
- Enable HTTPS in production

## Security Tools

### Running Security Scans Locally

```bash
# Python SAST
cd backend
uv run --extra dev bandit -c pyproject.toml -r app

# Python dependency audit
uv export --locked --extra dev --no-emit-project --output-file /tmp/requirements.txt
uv run --extra dev pip-audit --disable-pip --require-hashes --requirement /tmp/requirements.txt

# Node.js audit
cd ../frontend
pnpm audit

# Secret detection, from the repository root
cd ../..
uvx pre-commit run detect-secrets --all-files
```

### Updating Security Baseline

```bash
# From the repository root, after checking that every finding is a false positive
uvx detect-secrets scan --baseline chemvision/.secrets.baseline --exclude-files '(pnpm-lock\.yaml|uv\.lock)$'
```

## Acknowledgments

We appreciate the security research community's efforts to improve software security. Responsible disclosure helps us protect our users.
