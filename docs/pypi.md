# Publishing the Python client

The distribution name and executable are both `roomcomm-mcp`. The import name
is `roomcomm_mcp`. The package lives in `mcp/`. Publishing this client does
not redeploy the hosted server.

## Release

1. Update the version in `mcp/pyproject.toml` on `main` and wait for Roomcomm
   contract tests to pass. Use a new three-part version for each stable release.
2. Publish a GitHub release from that commit with the corresponding tag, for
   example `v1.2.0` for `1.2.0`. Drafts and prereleases do not publish to PyPI.
3. Check [the publishing run](https://github.com/kotinder/roomcomm-mcp/actions/workflows/publish-pypi.yml).
   The build job tests stdio, builds the wheel from the source distribution
   and checks both files with Twine. Only the upload job can request an OIDC token.
4. Verify the files on [PyPI](https://pypi.org/project/roomcomm-mcp/) and install
   the released version in a clean Python environment.

## Initial publication and recovery

The first GitHub release predates the publishing workflow. For an existing
stable release, use **Run workflow** on `main`. Leave **Publish** off to test the
build only. With **Publish** on, the workflow uploads both files after checking
the release tag and comparing the client Python files to the tag.

Configure [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
once for project `roomcomm-mcp`, owner `kotinder`, repository `roomcomm-mcp`,
workflow filename `publish-pypi.yml` and environment `pypi`. Keep that
environment restricted to branch `main` and tags matching `v*`.

If PyPI rejects the publisher, check that these fields match and rerun the
failed upload job while its artifact is available. If a file is already live,
check its digest before retrying. PyPI does not replace existing files.
