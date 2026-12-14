const cancelled = process.env.MARY_JOB_CANCELLED === "true";
if (!cancelled) {
  process.exitCode = 0;
} else {
  process.stdout.write("agent-sdk 0.7.7 has no command that cancels one session\n");
  process.exitCode = 0;
}
