---
name: slurm-ops
description: Submits, watches and resumes Slurm jobs through checked scripts. Use for any training, inference, preprocessing or profiling on a cluster, and when a job failed, hung or hit its time limit.
---

# Slurm operations

Login nodes are for editing, submitting and checking status. Scripts are in `skills/slurm-ops/scripts/`.

1. Describe the job in a file under the configs folder, from `skills/slurm-ops/job.example.toml`.
2. `submit.py <job.toml>` is a dry run: it checks the environment, disk, time and resume settings and prints the script.
3. `submit.py <job.toml> --smoke --submit` runs `smoke_command` for a few minutes. The full job stays blocked until a smoke job completes for the same code and config.
4. `submit.py <job.toml> --submit`, with `--chain <n>` when training outlasts one time limit.
5. `status.py` reports each job as COMPLETED, OOM, TIMEOUT, NODE_FAIL, PREEMPTED, DIST_HANG, CODE_ERROR or UNKNOWN with the end of its log. Check again at a pace that fits the job's length.

After OOM, CODE_ERROR, DIST_HANG or UNKNOWN, find the cause and change the code or config; an identical job is refused. TIMEOUT, NODE_FAIL and PREEMPTED can be resubmitted.

Jobs over the long-job limit need a `[resume]` section. The training process must save a checkpoint on SIGUSR1, load the latest one at start, and give the same result when started twice. `resume_test` names the test that proves it; run that test first.
