use std::collections::HashSet;

use argh::FromArgs;
use rand::{rngs::StdRng, SeedableRng};

use super::*;

#[test]
fn language_order() {
    assert_eq!(weights::WEIGHTS.map(|(language, _)| language), LANGUAGES);
}

#[test]
fn unique_options() {
    for language in LANGUAGES {
        for random in [true, false] {
            let options = Game::get_options(language, u32::MAX, random);

            assert_eq!(options.len(), 4);
            assert!(options.contains(&language));
            assert_eq!(options.iter().collect::<HashSet<_>>().len(), 4);
        }
    }
}

#[test]
fn random_flag() {
    let parse = |args: &[&str]| crate::Args::from_args(&["guess-that-lang"], args).unwrap();

    assert!(!parse(&[]).random);
    assert!(parse(&["--random"]).random);
}

#[test]
fn zero_weights() {
    let weights = [0; LANGUAGES.len()];
    let options = Game::sample_options("Rust", FULL_DIFFICULTY, &weights, &mut thread_rng());

    assert!(options.contains(&"Rust"));
    assert_eq!(options.iter().collect::<HashSet<_>>().len(), 4);
}

#[test]
fn difficulty() {
    // Only one language has any weight. The other two must be picked at random.
    let mut weights = [0; LANGUAGES.len()];
    weights[1] = 1;

    let hits = |score| {
        let mut rng = StdRng::seed_from_u64(42);

        (0..512)
            .filter(|_| {
                Game::sample_options(LANGUAGES[0], score, &weights, &mut rng)
                    .contains(&LANGUAGES[1])
            })
            .count()
    };

    let halfway = hits(FULL_DIFFICULTY / 2);

    assert!(hits(0) < halfway);
    assert!(halfway < 512);
    assert_eq!(hits(FULL_DIFFICULTY), 512);
}
