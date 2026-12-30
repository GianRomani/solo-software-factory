---
name: security-scan
description: Scan the project for security vulnerabilities and produce a severity-ranked report.
---

# Security Scan

Scan the project for security vulnerabilities using automated scanning tools (if configured) and manual checks.

## Steps

### 1. Automated Scan
If a code scanning tool or MCP server is configured for the project, run it on the project root directory and capture the summary. Otherwise proceed with the manual checks below.

### 2. Secrets Check
Search the codebase for potential hardcoded secrets:
- API keys, tokens, passwords in source files
- `.env` files committed to git
- Credentials in configuration files
- Private keys or certificates

Use grep patterns: `password\s*=`, `api_key`, `secret`, `token\s*=`, `BEGIN (RSA|DSA|EC) PRIVATE KEY`

### 3. Dependency Check
If `requirements.txt`, `pyproject.toml`, or `package.json` exists:
- Check for known vulnerable package versions
- Flag pinned versions that are significantly outdated

### 4. Authorization Check

Injection and secrets scanning misses the most common serious flaw in an API: an endpoint that
never checks the caller owns the thing they asked for. For every route, list each identifier
parameter and establish where its value comes from.

- Is each tenant, customer, org, or object id **derived from the verified token**, or accepted from
  the request body, query string, or path?
- Where a resource is fetched by id, does the query carry a tenant condition, or only the id?
- Are ids sequential integers (trivially enumerable) or unguessable values?
- Do two endpoints in the same codebase handle the same identifier differently? Inconsistency is
  the usual shape of this bug, not uniform absence.

Authentication libraries never inspect request parameters, so this check belongs to the endpoint
and is easy to omit. Before rating anything found here, establish **who can obtain a credential**
that reaches the route — an exposure is not rateable until the attacker population is named.

### 5. Code Pattern Check
Search for dangerous code patterns:
- `shell=True` in subprocess calls
- SQL string concatenation (f-strings or .format() with SQL)
- `eval()` or `exec()` usage
- Unsanitized file path operations
- Disabled SSL verification (`verify=False`)
- Pickle deserialization of untrusted data

### 6. Configuration Check
- Verify DEBUG is not enabled in production configs
- Check for overly permissive CORS settings
- Look for default credentials in config files

### 6. Report
Produce a severity-ranked report:
- **CRITICAL**: Hardcoded secrets, RCE vectors, SQL injection
- **HIGH**: Shell injection, path traversal, disabled SSL
- **MEDIUM**: Outdated dependencies, overly permissive configs
- **LOW**: Missing security headers, debug mode in non-prod configs

Include file path, line number, and recommended fix for each finding.
