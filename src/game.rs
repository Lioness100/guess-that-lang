use std::{
    io::stdout,
    ops::ControlFlow,
    sync::{
        mpsc::{self, Receiver},
        Arc, Mutex,
    },
    thread,
    time::Duration,
};

use crossterm::{
    cursor::{MoveTo, Show},
    execute,
    style::Stylize,
    terminal::{disable_raw_mode, Clear, ClearType, LeaveAlternateScreen},
};
use rand::{seq::SliceRandom, thread_rng, Rng};

#[cfg(test)]
mod tests;
mod weights;

use crate::{
    providers::{gists::GistProvider, repos::RepositoryProvider, GithubProvider},
    terminal::Terminal,
    Config, Result, ARGS, CONFIG,
};

/// The prompt to be shown before the options in [`Terminal::print_round_info`].
pub const PROMPT: &str = "Which programming language is this? (Type the corresponding number)";

/// All valid languages (based on the Stack Overflow 2022 Developer survey,
/// but substituting VBA for Dockerfile).
pub const LANGUAGES: [&str; 25] = [
    "Assembly",
    "Shell",
    "C",
    "C#",
    "C++",
    "CSS",
    "Dart",
    "Dockerfile",
    "Go",
    "Groovy",
    "HTML",
    "Java",
    "JavaScript",
    "Kotlin",
    "Lua",
    "MATLAB",
    "PHP",
    "PowerShell",
    "Python",
    "R",
    "Ruby",
    "Rust",
    "SQL",
    "Swift",
    "TypeScript",
];

const FULL_DIFFICULTY: u32 = 1_000;

/// How many rounds to keep ready. Kept small because GitHub's code search is
/// limited to 10 requests per minute.
const PREFETCH_DEPTH: usize = 2;

/// A round's code, highlighted for a given terminal width.
pub struct Round {
    pub language: String,
    pub code: String,
    pub lines: Vec<(String, String)>,
    pub width: usize,
}

impl Round {
    /// Returns [`None`] if the code has nothing left to show.
    pub fn new(terminal: &Terminal, language: String, code: String, width: usize) -> Option<Self> {
        let lines = terminal.parse_code(&code, terminal.get_highlighter(&language), &width)?;

        Some(Self {
            language,
            code,
            lines,
            width,
        })
    }

    fn load(provider: &mut dyn GithubProvider, terminal: &Terminal) -> Result<Self> {
        let width = Terminal::width()?;

        loop {
            let data = provider.get_code()?;
            if let Some(round) = Self::new(terminal, data.language, data.code, width) {
                return Ok(round);
            }
        }
    }
}

/// The all-encompassing game struct.
pub struct Game {
    pub points: u32,
    pub terminal: Arc<Terminal>,
    pub rounds: Receiver<Result<Round>>,
}

/// Cleanup terminal after the Game is over (this will also account for
/// unexpected errors).
impl Drop for Game {
    fn drop(&mut self) {
        let _raw = disable_raw_mode();
        let _leave = execute!(self.terminal.stdout.lock(), Show, LeaveAlternateScreen);

        println!(
            "\nYou scored {} points!",
            self.points.to_string().green().bold()
        );

        if self.points > CONFIG.high_score {
            if CONFIG.high_score > 0 {
                println!(
                    "You beat your high score of {}!\n\nShare it: {}",
                    CONFIG.high_score.to_string().magenta().bold(),
                    "https://github.com/Lioness100/guess-that-lang/discussions/6"
                        .cyan()
                        .bold()
                );
            }

            if let Ok(mut config) = confy::load::<Config>("guess-that-lang") {
                config.high_score = self.points;
                let _config = confy::store("guess-that-lang", config);
            }
        }
    }
}

impl Game {
    /// Create new game.
    pub fn new() -> Result<Self> {
        let mut provider: Box<dyn GithubProvider> = match ARGS
            .provider
            .as_ref()
            .unwrap_or(&String::from("repos"))
            .as_str()
        {
            "gists" => Box::new(GistProvider::new()?),
            "repos" => Box::new(RepositoryProvider::new()?),
            _ => return Err("Invalid github provider (repos/gists)".into()),
        };

        let terminal = Arc::new(Terminal::new()?);

        // Fetch and highlight upcoming rounds on a background thread, so the
        // next round is usually ready by the time the player answers. The
        // worker holds one round while the channel buffers the rest.
        let (sender, rounds) = mpsc::sync_channel(PREFETCH_DEPTH - 1);
        let worker_terminal = Arc::clone(&terminal);

        thread::spawn(move || loop {
            // Retry, since GitHub searches sometimes come back empty.
            let mut load = || Round::load(&mut *provider, &worker_terminal);
            let round = load().or_else(|_| load()).or_else(|_| load());
            let failed = round.is_err();

            // Stop once the game is over or the provider keeps failing.
            if sender.send(round).is_err() || failed {
                break;
            }
        });

        Ok(Self {
            points: 0,
            terminal,
            rounds,
        })
    }

    /// Pick similar languages more often as the score goes up.
    #[must_use]
    pub fn get_options(correct_language: &str, points: u32, random: bool) -> Vec<&str> {
        let weights = weights::WEIGHTS
            .iter()
            .find(|(language, _)| *language == correct_language)
            .map_or(&[0; LANGUAGES.len()], |(_, weights)| weights);

        let score = if random {
            0
        } else {
            points.min(FULL_DIFFICULTY)
        };

        Self::sample_options(correct_language, score, weights, &mut thread_rng())
    }

    fn sample_options<'a>(
        correct: &'a str,
        score: u32,
        weights: &[u16; LANGUAGES.len()],
        rng: &mut impl Rng,
    ) -> Vec<&'a str> {
        let mut options = vec![correct];
        let mut remaining: Vec<_> = (0..LANGUAGES.len())
            .filter(|&i| LANGUAGES[i] != correct)
            .collect();

        while options.len() < 4 {
            let choice = if rng.gen_ratio(score, FULL_DIFFICULTY) {
                remaining
                    .choose_weighted(rng, |&i| u32::from(weights[i]))
                    .ok()
            } else {
                None
            };

            // Fall back to a random language if all remaining weights are zero.
            let &index = choice.unwrap_or_else(|| remaining.choose(rng).unwrap());

            options.push(LANGUAGES[index]);
            remaining.retain(|&i| i != index);
        }

        options.shuffle(rng);
        options
    }

    /// Start a new round, which is called in the main function with a for loop.
    pub fn start_new_round(&mut self) -> Result<ControlFlow<()>> {
        let width = Terminal::width()?;
        let round = self.rounds.recv().map_err(|_| "round loader stopped")??;

        // Re-highlight the code if the terminal was resized since it loaded.
        let round = if round.width == width {
            round
        } else {
            match Round::new(&self.terminal, round.language, round.code, width) {
                Some(round) => round,
                // If there is no valid code, skip this round via recursion.
                None => return self.start_new_round(),
            }
        };

        let Round {
            language,
            lines: code,
            ..
        } = &round;

        let options = Self::get_options(language, self.points, ARGS.random);

        self.terminal
            .print_round_info(&options, code, &width, self.points)?;

        let available_points = Mutex::new(100.0);
        let (sender, receiver) = mpsc::channel();

        // [`Terminal::start_showing_code`] and [`Terminal::read_input_char`]
        // both create blocking loops, so they have to be used in separate threads.
        thread::scope(|s| {
            let display = s.spawn(|| {
                self.terminal
                    .start_showing_code(code, &available_points, receiver)
            });

            let input = s.spawn(|| {
                let input = Terminal::read_input_char()?;

                // Notifies [`Terminal::start_showing_code`] to not show the
                // next line.
                let sender = sender;
                let _ = sender.send(());

                if input == 'q' || input == 'c' {
                    Ok(ControlFlow::Break(()))
                } else {
                    let result = self.terminal.process_input(
                        input.to_digit(10).ok_or("invalid input")?,
                        &options,
                        language,
                        &available_points,
                        &mut self.points,
                    );

                    // Let the user visually process the result. If they got it
                    // correct, [`Game::start_next_round`] waits instead.
                    if let Ok(ControlFlow::Break(())) = result {
                        thread::sleep(Duration::from_millis(1500));
                    }

                    result
                }
            });

            display.join().unwrap()?;
            input.join().unwrap()
        })
    }

    /// Wait 1.5 seconds for the user to visually process they got the right
    /// answer, then start the next round. Upcoming rounds are fetched in the
    /// background, so the next one is usually ready by then.
    pub fn start_next_round(&mut self) -> Result<ControlFlow<()>> {
        thread::sleep(Duration::from_millis(1500));
        execute!(stdout().lock(), Clear(ClearType::All), MoveTo(0, 0))?;

        self.start_new_round()
    }
}
