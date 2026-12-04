"""Publish one tested, uniquely versioned public Nightly image.

Fixed version tags are never overwritten. A retry can reuse a matching image after
retesting it; this also supports making the initial GHCR package public in the UI.
"""

import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "Xelator23/xelavie-burner"
IMAGE = "ghcr.io/xelator23/xelavie-burner"


def version_key(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)-nightly\.(\d{8})\.([1-9]\d*)", version)
    if not match:
        raise ValueError("VERSION muss eine eindeutige Nightly-Version enthalten.")
    datetime.strptime(match.group(4), "%Y%m%d")
    return tuple(int(part) for part in match.groups())


def api(route):
    request = urllib.request.Request("https://api.github.com/" + route, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Xelavie-Burner-release",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def validate():
    version = (ROOT / "VERSION").read_text().strip()
    version_key(version)
    tag = os.environ.get("RELEASE_TAG", "")
    if tag != "v" + version:
        raise ValueError("Release-Tag und VERSION stimmen nicht überein.")
    if os.environ.get("GITHUB_REPOSITORY", REPOSITORY) != REPOSITORY:
        raise ValueError("Veröffentlichung nur aus dem ursprünglichen Repository erlaubt.")
    repository = api("repos/" + REPOSITORY)
    if repository.get("private") is not False or repository.get("visibility") != "public":
        raise ValueError("Das Burner-Repository muss öffentlich sein.")
    release = api(f"repos/{REPOSITORY}/releases/tags/{urllib.parse.quote(tag, safe='')}")
    if release.get("draft") or not release.get("prerelease") or release.get("tag_name") != tag:
        raise ValueError("Ein veröffentlichter GitHub-Pre-release ist erforderlich.")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    commit = api(f"repos/{REPOSITORY}/commits/{urllib.parse.quote(tag, safe='')}")
    if commit.get("sha") != revision:
        raise ValueError("Ausgecheckter Commit gehört nicht zum Release-Tag.")
    print(f"Öffentlicher Nightly-Release bestätigt: {tag} ({revision[:12]})", flush=True)
    return version, revision


def registry_digest(tag):
    """Return None only for a registry 404, never for auth/network errors."""
    actor = os.environ.get("GITHUB_ACTOR", "Xelator23")
    encoded = base64.b64encode((actor + ":" + os.environ["GH_TOKEN"]).encode()).decode()
    query = urllib.parse.urlencode({"service": "ghcr.io", "scope": "repository:xelator23/xelavie-burner:pull"})
    request = urllib.request.Request("https://ghcr.io/token?" + query,
                                     headers={"Authorization": "Basic " + encoded})
    with urllib.request.urlopen(request, timeout=30) as response:
        token = json.load(response)["token"]
    request = urllib.request.Request(f"https://ghcr.io/v2/xelator23/xelavie-burner/manifests/{tag}",
        method="HEAD", headers={"Authorization": "Bearer " + token,
        "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            digest = response.headers.get("Docker-Content-Digest", "")
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                raise ValueError("Registry hat keinen gültigen Image-Digest geliefert.")
            return digest
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def run(*args, environment=None):
    subprocess.run(args, cwd=ROOT, env=environment, check=True)


def inspect_image(image, version, revision, environment):
    labels = json.loads(subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", image],
        text=True, env=environment))
    if labels.get("org.opencontainers.image.version") != version:
        raise ValueError("Image-Version stimmt nicht mit dem Release überein.")
    if labels.get("org.opencontainers.image.revision") != revision:
        raise ValueError("Versionstag gehört bereits zu einem anderen Commit und wird nicht überschrieben.")
    if labels.get("org.opencontainers.image.source") != "https://github.com/" + REPOSITORY:
        raise ValueError("Image gehört nicht zum Burner-Repository.")


def await_public_package():
    for attempt in range(61):
        try:
            package = api("users/Xelator23/packages/container/xelavie-burner")
            if package.get("visibility") == "public":
                print("Container-Paket ist öffentlich.", flush=True)
                return
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        if attempt == 0:
            print("Warte auf öffentliche GHCR-Sichtbarkeit. Bei der ersten Veröffentlichung: "
                  "GitHub → Packages → xelavie-burner → Package settings → Change visibility → Public. "
                  "Der Nightly-Tag wird erst danach veröffentlicht.", flush=True)
        if attempt < 60:
            time.sleep(10)
    raise ValueError("GHCR-Paket ist noch nicht öffentlich. Sichtbarkeit umstellen und diesen Workflow erneut starten.")


def verify_latest_nightly(version):
    current = version_key(version)
    for release in api(f"repos/{REPOSITORY}/releases?per_page=100"):
        if release.get("draft"):
            continue
        tag = release.get("tag_name", "")
        if not tag.startswith("v"):
            continue
        try:
            other = version_key(tag[1:])
        except ValueError:
            continue
        if other > current:
            raise ValueError("Ein neuerer Nightly-Release existiert bereits; der Updatekanal wird nicht zurückgesetzt.")


def publish():
    version, revision = validate()
    tested = os.environ["TEST_IMAGE"]
    fixed = IMAGE + ":" + version
    nightly = IMAGE + ":nightly"
    with tempfile.TemporaryDirectory(prefix="burner-registry-") as config:
        environment = os.environ | {"DOCKER_CONFIG": config}
        subprocess.run(["docker", "login", "ghcr.io", "--username", os.environ.get("GITHUB_ACTOR", "Xelator23"),
                        "--password-stdin"], input=os.environ["GH_TOKEN"], text=True, env=environment, check=True)
        try:
            inspect_image(tested, version, revision, environment)
            try:
                api("users/Xelator23/packages/container/xelavie-burner")
                package_exists = True
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                package_exists = False
            digest = registry_digest(version) if package_exists else None
            if digest:
                print("Vorhandenen festen Versionstag prüfen; kein Überschreiben.", flush=True)
                run("docker", "pull", fixed, environment=environment)
                inspect_image(fixed, version, revision, environment)
                run("docker", "run", "--rm", "--network", "none", "--entrypoint", "python", fixed,
                    "/opt/burner/scripts/container_smoke.py", environment=environment)
            else:
                run("docker", "tag", tested, fixed, environment=environment)
                run("docker", "push", fixed, environment=environment)
                digest = registry_digest(version)
                if not digest:
                    raise ValueError("Fester Versionstag ist nach dem Upload nicht abrufbar.")
            await_public_package()
            verify_latest_nightly(version)
            run("docker", "tag", fixed, nightly, environment=environment)
            run("docker", "push", nightly, environment=environment)
            if registry_digest("nightly") != digest:
                raise ValueError("Nightly- und Versionstag verweisen nicht auf denselben Image-Digest.")
            summary = f"Image: `{fixed}`\n\nUpdatekanal: `{nightly}`\n\nDigest: `{digest}`\n\nSichtbarkeit: öffentlich.\n"
            print(summary, flush=True)
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
                    output.write(summary)
        finally:
            subprocess.run(["docker", "logout", "ghcr.io"], env=environment, check=False)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"validate", "publish"}:
        raise SystemExit("Usage: publish.py validate|publish")
    if sys.argv[1] == "validate":
        validate()
    else:
        publish()
