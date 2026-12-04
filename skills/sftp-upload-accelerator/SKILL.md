---
name: sftp-upload-accelerator
description: Upload large files to SSH/SFTP hosts efficiently and reliably. Use when transferring multi-gigabyte datasets, model weights, or code bundles, especially when the connection is slow or unstable.
---

# SSH/SFTP Upload Accelerator

Move user-authorized files to a remote SSH host with the shortest practical transfer time, resumable progress, and a verified final artifact.

## Choose the transfer method

- Confirm the local file exists and record its exact byte size. Confirm the destination directory and available remote disk space before sending a multi-gigabyte file.
- If the user gives a destination, use it. Otherwise use an existing project directory only when its purpose is clear; do not overwrite an existing file without checking it.
- For a small or moderate upload, start with SFTP. For a large upload, benchmark the actual host with a temporary file (for example 16–32 MiB), then estimate transfer time from measured throughput rather than assumptions. Remove the temporary file locally and remotely.
- Continue with a single SFTP stream when its speed and ETA are acceptable. If it disconnects, inspect the remote partial-file size and resume with OpenSSH SFTP `reput` instead of restarting from byte zero.
- If a multi-gigabyte transfer is unacceptably slow on one stream, use several independent authenticated SFTP connections to upload non-overlapping chunks. Start with 4–6 workers; increase only if measured aggregate throughput improves. More than 8 connections can trigger resets or reduce throughput.

## Parallel chunk transfer

- Give each transfer a unique temporary remote directory. Never reuse or delete pre-existing chunk directories based only on similar names.
- Split the source by byte offsets, keeping each chunk's start, end, and expected size explicit. Each worker should open its own SSH/SFTP connection and transfer one chunk at a time.
- Make each chunk resumable: after a disconnect, read the remote chunk length and continue from that byte offset. Retry transient connection failures with a short bounded delay; report repeated failures instead of looping silently.
- Track acknowledged remote bytes where practical. Pipelined SFTP writes can make local progress look ahead of data actually committed remotely.
- Once every chunk has the expected size, concatenate them in numeric order into a temporary file beside the destination, then atomically rename it to the final name. Do not assemble or publish a partial archive.
- Verify final byte size and, for important or very large artifacts, compare SHA-256 hashes on both ends. Delete only the unique temporary chunk directory created for this transfer, and only after verification succeeds. Preserve partial chunks after a failed run so they can be resumed.

## Credentials, side effects, and progress

- Never put passwords or tokens in command-line arguments, source files, logs, or status messages. Use an interactive password prompt or an approved credential mechanism; keep secrets in memory only as needed.
- Respect SSH host-key prompts. If the key is already known under another hostname, compare the fingerprint before accepting it.
- Upload only the files and destinations the user authorized. Avoid changing remote code, extracting archives, or starting training unless separately requested.
- Run long transfers asynchronously, retain a progress handle, and report the remote path, bytes sent, current throughput, and any interruption. Do not leave the user waiting without updates.
- On completion, state the final remote path and verified size; distinguish size verification from checksum verification.
