# YakouPanel source bundle

This directory contains the exact `source.tar.gz` archive embedded in the published `YakouPanel-V2.0-Unified-Native-RC1.zip`, split into 14 Git blobs so it can be retrieved through GitHub without one oversized binary blob.

## Important version note

These parts reproduce the existing **YakouPanel 2.0 RC1 source snapshot**. They are not a YakouPanel 2.1 update and must not be installed over a production host as an update.

## Verify and reassemble

From the repository root, extract the reference archive from the release ZIP, then compare it byte-for-byte to the reassembled parts:

```bash
mkdir -p /tmp/yakoupanel-source
unzip -p YakouPanel-V2.0-Unified-Native-RC1.zip \
  YakouPanel-V2.0-Unified-Native-RC1/source.tar.gz \
  > /tmp/yakoupanel-source/reference-source.tar.gz

bash source-bundle/assemble-source.sh \
  /tmp/yakoupanel-source/reference-source.tar.gz \
  /tmp/yakoupanel-source/reassembled-source.tar.gz

sha256sum /tmp/yakoupanel-source/reassembled-source.tar.gz
```

Expected SHA-256:

`d9ab5c51773a0d7ca0fb775d353102e960fcfc1651b126806dd2c74d362d90be`

The assembly script verifies each part using its Git blob SHA-1 and then requires the concatenated archive to be byte-identical to the release bundle's reference archive.

The CI workflow runs the source release's existing full build and test script after this verification.
