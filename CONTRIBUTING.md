# Contributing

Please use the issue tracker to report a reproducible bug or discuss an improvement.

- Describe the expected and actual CLI status, coverage and findings.
- Include your Python version, optional Pillow version, and the command you ran.
- Prefer a small synthetic manifest and generated pixels. Do not upload private footage, tokens, confidential manifests, or other content you cannot share.
- For code changes, add a focused regression test that exercises the CLI. Preserve the distinction between bytes observed and frames merely declared; never infer renderer authenticity or automatic release approval.
- Run `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` from the repository root. When Pillow is unavailable, optional PNG tests skip.
- Keep dependencies optional and changes narrowly scoped. Any changes to the manifest format should explain compatibility and migration.

By contributing code, you agree that your contribution may be distributed under the project's MIT license. Disclose relevant automated assistance and review/test the changes you submit.
