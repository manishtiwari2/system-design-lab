"""Crash and freeze the job scheduler, and count what gets lost or done twice."""

from __future__ import annotations

from job_scheduler import Job, offset
from simulation import Faults, Simulation

SEED = 8
JOBS, EVERY = 200, 300  # each job runs every 5 minutes
SECONDS = 3600
SCHEDULER_CRASH = 0.02  # chance after each step of the scheduler
WORKER_CRASH = 0.05  # chance in the middle of a job, and again just before the acknowledgement
SLOW = 0.03  # chance that a job outlasts the queue's patience and is given to a second worker
SETTLE = 400  # seconds without new faults, so that runs that were given back can finish

FROZEN = 600  # seconds the first scheduler is frozen in part 3

HOURLY, JOB_SECONDS = 2_000, 2  # part 4: jobs due at 10:00:00, and how long each one takes
SPREAD = 600  # seconds over which their start is spread
HOUR = 60  # when "10:00:00" is, in simulated seconds


def busy_hour(faults: Faults, **mistakes: bool) -> tuple[int, int, int, int]:
    """Runs planned, lost and repeated, and the number of crashes."""
    sim = Simulation(SEED, **mistakes)
    for n in range(JOBS):
        sim.service.add(Job(f"job-{n}", sim.rng.randrange(EVERY), EVERY))
    sim.run(SECONDS, faults)
    sim.run(SETTLE)
    return *sim.lost_and_repeated(SECONDS), sim.crashes


def frozen_scheduler(**mistakes: bool) -> tuple[int, int, int]:
    """Seconds the next run time jumped back, runs queued needlessly, runs applied twice."""
    sim = Simulation(SEED, schedulers=2, **mistakes)
    sim.service.add(Job("report", first_run_at=60, every=60))
    sim.run(60)
    scan = sim.schedulers[0].scan()
    next(scan)  # the run is on the queue, its next run time isn't saved yet, and now it freezes
    sim.queued += 1
    sim.back_at[0] = sim.clock.now + FROZEN
    sim.run(FROZEN)  # the second scheduler takes over
    before = sim.service.next_run("report")
    next(scan)  # the first one wakes up and finishes what it was doing
    jumped_back = before - sim.service.next_run("report")
    end = int(sim.clock.now) + 1
    sim.run(30)
    planned, _, repeated = sim.lost_and_repeated(end)
    return jumped_back, sim.queued - planned, repeated


def top_of_the_hour(spread: int) -> tuple[int, float, float]:
    """Longest queue, latest start of an hourly job, and how long an urgent job waited."""
    sim = Simulation(SEED, job_seconds=(JOB_SECONDS, JOB_SECONDS))
    for n in range(HOURLY):
        delay = offset(f"hourly-{n}", spread) if spread else 0
        sim.service.add(Job(f"hourly-{n}", HOUR + delay, 3600))
    urgent = Job("urgent", HOUR + 10)
    sim.service.add(urgent)
    sim.run(HOUR + SPREAD)
    while len(sim.service.queue):
        sim.run(1)
    waited = sim.applied_at[urgent.id, urgent.first_run_at] - JOB_SECONDS - urgent.first_run_at
    return sim.longest_queue, max(sim.applied_at.values()) - JOB_SECONDS - HOUR, waited


def main() -> None:
    print("SIMULATION: 3 schedulers and 20 workers, built from chapters 06, 09 and 13\n")

    print(f"[1/4] {JOBS} jobs, every {EVERY // 60} minutes for an hour. The scheduler crashes with "
          f"a {SCHEDULER_CRASH:.0%} chance\n      after each step")
    head = f"{'runs':>7}{'crashes':>9}{'lost':>6}{'applied twice':>15}"
    print(f"      {'':<38}{head}")
    faults = Faults(scheduler_crash=SCHEDULER_CRASH)
    first = {}
    for label, mistakes in (("save the next time, then queue the run", {"save_first": True}),
                            ("queue, then save, without run keys", {"run_keys": False}),
                            ("queue, then save, with run keys", {})):
        first[label] = runs, lost, repeated, crashes = busy_hour(faults, **mistakes)
        print(f"      {label:<38}{runs:>7,}{crashes:>9}{lost:>6}{repeated:>15}")

    print(f"\n[2/4] The same jobs. Now workers crash: {WORKER_CRASH:.0%} during a job, "
          f"{WORKER_CRASH:.0%} right after it.\n      {SLOW:.0%} of the jobs are so slow that a "
          "second worker gets them too")
    print(f"      {'':<38}{head}")
    faults = Faults(crash_during=WORKER_CRASH, crash_after=WORKER_CRASH, slow=SLOW)
    for label, mistakes in (("acknowledge before the job", {"ack_first": True}),
                            ("acknowledge after it, without run keys", {"run_keys": False}),
                            ("acknowledge after it, with run keys", {})):
        runs, lost, repeated, crashes = busy_hour(faults, **mistakes)
        print(f"      {label:<38}{runs:>7,}{crashes:>9}{lost:>6}{repeated:>15}")

    print(f"\n[3/4] A scheduler queues a run and freezes for {FROZEN // 60} minutes. Another takes "
          "over. The first\n      one wakes up and saves its old next run time")
    print(f"      {'fencing token':<15}{'run keys':<10}{'time jumps back':>16}"
          f"{'queued needlessly':>19}{'applied twice':>15}")
    for tokens, keys in ((False, False), (True, False), (False, True), (True, True)):
        back, extra, repeated = frozen_scheduler(check_tokens=tokens, run_keys=keys)
        print(f"      {'checked' if tokens else 'ignored':<15}{'yes' if keys else 'no':<10}"
              f"{f'{back} s':>16}{extra:>19}{repeated:>15}")

    print(f"\n[4/4] {HOURLY:,} hourly jobs of {JOB_SECONDS} s each are due at 10:00:00. "
          "An urgent job is due at 10:00:10")
    print(f"      {'':<32}{'longest queue':>14}{'last hourly start':>19}{'urgent job waits':>18}")
    for label, spread in (("all at 10:00:00", 0),
                          (f"spread over {SPREAD // 60} minutes by ID", SPREAD)):
        queue, last, waited = top_of_the_hour(spread)
        print(f"      {label:<32}{queue:>14,}{f'+{last:.0f} s':>19}{f'{waited:.0f} s':>18}")

    everything = Faults(SCHEDULER_CRASH, WORKER_CRASH, WORKER_CRASH, SLOW)
    runs, lost, repeated, crashes = busy_hour(everything)
    print(f"\nRESULT: with all these faults at once, {crashes} crashes in {runs:,} runs: "
          f"{lost} lost and {repeated} applied twice.")


if __name__ == "__main__":
    main()
