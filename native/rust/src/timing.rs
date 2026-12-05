//! The method of the timings, the one of the Python benchmark (`sbmlsim_compare.benchmark`):
//! a round is the median of its timed calls after its warm ups, and a phase is the median of
//! its rounds, so neither a slow call nor a slow round moves it.

use std::time::Instant;

use crate::measurement::median;

/// The time of every round of a function: `warmups` untimed calls, then the median of
/// `repetitions` timed calls, `rounds` times.
pub fn rounds<E>(
    repetitions: usize,
    warmups: usize,
    rounds: usize,
    mut function: impl FnMut() -> Result<(), E>,
) -> Result<Vec<f64>, E> {
    (0..rounds)
        .map(|_| {
            for _ in 0..warmups {
                function()?;
            }
            let times: Vec<f64> = (0..repetitions)
                .map(|_| {
                    let start = Instant::now();
                    function()?;
                    Ok(start.elapsed().as_secs_f64())
                })
                .collect::<Result<_, E>>()?;
            Ok(median(&times))
        })
        .collect()
}
