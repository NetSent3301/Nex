# Roadmap

## v0.1.0 — Foundation
- [x] Project structure
- [ ] Basic chat API
- [ ] LLM integration (Gemini)
- [ ] File read/write tools
- [ ] Terminal execution

## v0.2.0 — Agent Loop
- [ ] Planning and decomposition
- [ ] Tool registry and auto-schema
- [ ] Conversation memory
- [ ] Streaming responses

## v0.3.0 — Frontend
- [ ] Electron shell
- [ ] Chat UI
- [ ] Sidebar with history
- [ ] Keyboard shortcuts

## v0.4.0 — Security Toolkit
- [x] `dns_lookup` — DNS records (A/AAAA/MX/NS/TXT/CNAME)
- [x] `whois_lookup` — RDAP/WHOIS registration data
- [x] `subdomain_enum` — passive enum via crt.sh (certificate transparency)
- [x] `http_fingerprint` — headers, server, technology stack
- [x] `tls_probe` — TLS certificate inspection
- [x] `hash_identify` — hash type identification (forensics)
- [x] `file_metadata` — magic bytes, hashes, timestamps, strings (forensics)
- [x] `port_scan` — TCP connect scan (scoped to loopback/NEX_SCAN_ALLOWLIST)
- [x] Tests + docs (see `docs/recon.md`)

## v0.6.0 — Orb + Cleanup (Current)
- [x] **Orb module**: Unified tool orchestrator (`backend/orb.py`)
- [x] **Tool registry cleanup**: Removed RefactorTool, MCPTool from default registry
- [x] **Enhanced documentation**: README, roadmap, api.md updates
- [ ] API endpoints for orb integration
- [ ] Frontend orb component
- [ ] Skill system integration
