# Security Policy

## Current state

This policy mixes what Prismarium does today with goals. What is true today:

- **Versions:** `VERSION` reads `0.4.1`; the first release, `v0.4.1`, is a pre-release. Only the latest `main` is maintained.
- **Authentication:** an optional password mode (a bcrypt hash and a signed session token) for clients on private
  network addresses. The default mode is `none`, which lets anyone on the private network in; connections from
  public addresses are always rejected, unless the request carries an `X-Forwarded-For` header naming a private or
  loopback address: `prismarium serve` currently trusts that header from any sender. There is no multi-factor
  authentication and there are no roles. See [Deployment models and access](docs/wiki/setup/deployment-models.md).
- **Transport:** Prismarium serves plain HTTP. Put a reverse proxy in front of it for TLS.
- **At rest:** the vault, the indexes and the configuration are stored unencrypted.
- **Secrets:** API keys can be read from environment variables named in the configuration, so they need not be
  written into the config file.
- **Input handling:** rendered HTML is sanitized, and results the chat model receives from tools are wrapped as
  untrusted content.
- **Automated scanning:** GitHub secret scanning and push protection are enabled. Dependabot security updates are
  disabled on purpose (dependencies are updated together in a scheduled application update), and no workflow runs
  SAST, DAST or container scanning.
- **Reporting:** GitHub's private vulnerability reporting is enabled (Security tab → Report a vulnerability). Prismarium
  publishes no email address: all contact goes through GitHub.

The sections that follow describe goals and intended practice, not what is in place today.

## Supported Versions

We take security seriously and provide security updates for the following versions:

| Version | Supported          |
| ------- | ------------------ |
| Latest  | :white_check_mark: |
| Previous Major | :white_check_mark: (6 months) |
| Older   | :x:                |

## Security Standards

As a research workspace, Prismarium handles sensitive academic data and must maintain high security standards:

### Data Protection
- **Research Data**: Protect confidentiality of research content and user data
- **Academic Content**: Respect copyright and licensing of processed literature
- **User Information**: Safeguard user credentials and personal information
- **API Keys**: Secure third-party service credentials and access tokens

### System Security
- **Authentication**: Implement secure authentication mechanisms
- **Authorization**: Follow principle of least privilege
- **Data Transmission**: Use encryption for data in transit
- **Data Storage**: Implement appropriate encryption for sensitive data at rest
- **Input Validation**: Validate and sanitize all user inputs
- **Dependency Management**: Keep dependencies updated and scan for vulnerabilities

## Reporting a Vulnerability

### What to Report

Please report security vulnerabilities if you discover:

- **Authentication/Authorization Issues**: Bypass or escalation vulnerabilities
- **Data Exposure**: Unintended access to research data or user information
- **Injection Vulnerabilities**: SQL, command, or script injection possibilities
- **Cryptographic Issues**: Weak encryption or key management problems
- **API Security Issues**: Vulnerabilities in API endpoints or access controls
- **Dependency Vulnerabilities**: Security issues in third-party dependencies
- **Academic Data Leakage**: Unintended exposure of copyrighted academic content
- **User Privacy Issues**: Violations of user privacy or data protection

### How to Report

**🔒 For Security Issues - DO NOT use public GitHub issues**

#### Reporting Method

1. **Private Vulnerability Disclosure**: use [GitHub's private vulnerability reporting](https://github.com/Prismarium/prismarium-server/security/advisories/new)

#### Report Contents

Please include:

- **Vulnerability Description**: Clear description of the security issue
- **Impact Assessment**: Potential impact and affected components
- **Reproduction Steps**: Detailed steps to reproduce the vulnerability
- **Proof of Concept**: Code or screenshots demonstrating the issue (if safe)
- **Suggested Fix**: If you have ideas for addressing the issue
- **Disclosure Timeline**: Your preferred timeline for public disclosure

#### Contact Information

- **Security reports**: [GitHub private vulnerability reporting](https://github.com/Prismarium/prismarium-server/security/advisories/new)
- **Project Lead**: @CServinL, through GitHub

### Response Process

#### Acknowledgment
- **Initial Response**: Within 2 business days
- **Confirmation**: Within 5 business days after initial assessment
- **Status Updates**: Weekly updates during investigation

#### Investigation Timeline
- **Critical Issues**: Immediate investigation (24-48 hours)
- **High Severity**: Investigation within 1 week
- **Medium/Low Severity**: Investigation within 2-4 weeks

#### Resolution Process
1. **Vulnerability Validation**: Confirm and assess the security issue
2. **Impact Analysis**: Determine scope and potential impact
3. **Fix Development**: Develop and test security patches
4. **Security Review**: Independent security review of the fix
5. **Release Planning**: Coordinate release of security updates
6. **Public Disclosure**: Coordinate responsible disclosure

## Security Best Practices

### For Contributors

#### Code Security
- **Input Validation**: Always validate and sanitize user inputs
- **Output Encoding**: Properly encode outputs to prevent injection attacks
- **Authentication**: Use strong authentication mechanisms
- **Session Management**: Implement secure session handling
- **Error Handling**: Avoid revealing sensitive information in error messages
- **Logging**: Log security events without exposing sensitive data

#### Dependency Management
- **Regular Updates**: Keep all dependencies up to date
- **Vulnerability Scanning**: Regularly scan for known vulnerabilities
- **License Compliance**: Ensure all dependencies meet security requirements
- **Minimal Dependencies**: Use only necessary dependencies

#### API Security
- **Rate Limiting**: Implement appropriate rate limiting
- **Access Controls**: Enforce proper authorization checks
- **Input Validation**: Validate all API inputs
- **Secure Communication**: Use HTTPS for all API communications
- **Token Management**: Securely handle authentication tokens

### For Users

#### Account Security
- **Strong Passwords**: Use strong, unique passwords
- **Two-Factor Authentication**: Enable 2FA when available
- **Access Reviews**: Regularly review account access and permissions
- **Secure Storage**: Store credentials securely

#### Data Protection
- **Sensitive Data**: Be cautious with sensitive research data
- **Access Controls**: Use appropriate access controls for shared data
- **Backup Security**: Ensure backups are properly secured
- **Data Retention**: Follow appropriate data retention policies

## Security Architecture

### Data Flow Security
- **Input Sanitization**: All inputs are validated and sanitized
- **Secure Processing**: Research data is processed securely
- **Output Filtering**: Outputs are filtered to prevent data leakage
- **Audit Logging**: Security events are logged for monitoring

### Authentication & Authorization
- **Multi-Factor Authentication**: Support for MFA where applicable
- **Role-Based Access**: Implement appropriate role-based access controls
- **Session Security**: Secure session management
- **API Security**: Secure API authentication and authorization

### Infrastructure Security
- **Network Security**: Secure network communications
- **Host Security**: Secure host configurations
- **Container Security**: Secure containerization when applicable
- **Cloud Security**: Follow cloud security best practices

## Compliance

### Academic Compliance
- **FERPA**: Comply with educational privacy requirements where applicable
- **Institutional Policies**: Align with academic institutional security policies
- **Research Ethics**: Maintain ethical research data handling

### Data Protection
- **GDPR**: Comply with European data protection regulations
- **CCPA**: Comply with California privacy regulations
- **Regional Requirements**: Adapt to local data protection requirements

### Industry Standards
- **OWASP**: Follow OWASP security guidelines
- **NIST**: Align with NIST cybersecurity frameworks
- **ISO 27001**: Consider ISO 27001 security management principles

## Security Monitoring

### Automated Monitoring
- **Dependency Scanning**: Automated vulnerability scanning of dependencies
- **Code Analysis**: Static application security testing (SAST)
- **Dynamic Testing**: Regular dynamic application security testing (DAST)
- **Container Scanning**: Security scanning of container images

### Manual Reviews
- **Code Reviews**: Security-focused code reviews for critical components
- **Architecture Reviews**: Regular security architecture reviews
- **Penetration Testing**: Periodic penetration testing
- **Compliance Audits**: Regular compliance and security audits

## Incident Response

### Response Team
- **Security Lead**: Primary security contact
- **Technical Lead**: Technical incident response
- **Communication Lead**: External communication coordination
- **Legal Counsel**: Legal and compliance guidance

### Response Process
1. **Detection**: Identify potential security incidents
2. **Assessment**: Evaluate severity and impact
3. **Containment**: Contain the security incident
4. **Investigation**: Investigate root cause and scope
5. **Eradication**: Remove threats and vulnerabilities
6. **Recovery**: Restore normal operations
7. **Lessons Learned**: Document and improve processes

## Security Updates

### Update Process
- **Security Patches**: Released as soon as possible for critical issues
- **Regular Updates**: Bundled with regular releases for non-critical issues
- **Emergency Updates**: Immediate updates for critical vulnerabilities
- **Communication**: Clear communication about security updates

### Notification Methods
- **GitHub Releases**: Security updates noted in release notes
- **Security Advisories**: GitHub security advisories for significant issues
- **Mailing List**: Security notification mailing list (to be established)
- **Documentation**: Updated security documentation

## Resources

### Security Tools
- **Dependency Scanning**: GitHub Dependabot, Snyk, or similar
- **Code Analysis**: CodeQL, SonarQube, or similar
- **Security Testing**: OWASP ZAP, Burp Suite, or similar
- **Monitoring**: Security monitoring and logging tools

### Educational Resources
- **OWASP**: OWASP security guidelines and best practices
- **NIST**: NIST cybersecurity framework and guidelines
- **Academic Security**: Academic data security best practices
- **Research Ethics**: Research data handling and ethics guidelines

## Contact Information

For non-security issues, please use the normal GitHub issue process.

For security-related questions or concerns:
- **GitHub**: @CServinL (Project Lead); use private vulnerability reporting for anything sensitive
- **Documentation**: This security policy and related documentation

---

**Last Updated**: September 14, 2025  
**Next Review**: March 14, 2026  
**Version**: 1.0