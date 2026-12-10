# Bundled dependency sources

Application source is published in the matching release source ZIP and Git tag. Its MIT license permits redistribution alongside dependencies under their own licenses. License files remain in the installed Python runtime and each distribution metadata directory. The setup payload summarizes them in `Source/THIRD_PARTY_NOTICES.txt`.

The Windows release includes unmodified PyMuPDF 1.28.2 binaries under the GNU Affero General Public License version 3. Matching upstream source archives and build scripts are published beside the installer as `pymupdf-1.28.2.tar.gz` and `mupdf-1.28.2-source.tar.gz`.

- [Matching release assets](https://github.com/votecoffee/AutoCADMCPServer/releases/tag/v26.1210.133204)
- [Upstream PyMuPDF source distribution](https://pypi.org/project/PyMuPDF/1.28.2/#files)
- SHA-256 `5e0be7908a715aa20333caddd73f1d6f01e4cd0c26e869fa2dd0b7f344da2249`

MuPDF source SHA-256 `44075a84e329db55b9bef5f342a70fd26d69e48ad1d33cb89d9664581c641156`. The official archive includes its `thirdparty` dependency sources.

PyMuPDF source/build instructions and license notices are retained within its upstream archive. Matching MuPDF sources are provided separately. A commercial Artifex license is not supplied. The release does not include Autodesk or ODA binaries.

Other bundled packages retain their upstream notices and source project URLs in their metadata. The reviewed shared framework source is in [CodexMCPBroker](https://github.com/votecoffee/CodexMCPBroker/tree/6c76d8a2850fda30e027a73a3dd51665b1bc7739), and the CPython 3.13.9 runtime retains its Python license and standard-library sources.
