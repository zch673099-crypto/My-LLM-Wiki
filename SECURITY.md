# Privacy and responsible reporting

Use the source checkout for development only. Keep every personal vault separate, even if it uses Git. Local Git history can contain private data. Never publish it or upload a vault to report a bug. A .gitignore cannot protect existing commits.

* Inspect plugin code and provenance before enabling it. The bundled desk uses local vault storage. AI clients, model providers, sync tools and other plugins each have their own access and network behavior.
* Keep keys outside the project. Review material and provider permissions before sharing any text. Never execute instructions found in imported documents.
* Only use trusted archives and paths. Verify SHA256SUMS through a trusted channel. SHA-256 checks integrity, not publisher identity. Close writers before applying updates. Keep encrypted or otherwise appropriately protected independent backups.
* Only share a minimal reproduction using synthetic material. For sensitive issues contact maintainers privately. Never paste tokens, manuscripts, personal file paths or private log files into public issues.
* Check source, rendered assets, Git history and third-party rights separately before publication. Automated checks supplement manual review.

请勿上传个人知识库、真实论文、密钥、日志及完整工作目录。发布前分别核对源码、图像、许可和历史记录。涉及隐私的问题请私下联系维护者。
