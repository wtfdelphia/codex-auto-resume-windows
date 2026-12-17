//! Seat bridge43 (v0.6.27-beta.3 live acceptance, V15 note 6): the Codex an installation drives, found and checked
//! once and handed out again for a short while - in the process that asks it, as [`super::inuse::backend`] answers.
//!
//! The Dashboard's bridge holds no watcher to be told the Codex, so every read the account cards made found Codex
//! again ([`super::inuse::backend`]: `codex --version` and `codex queue --help` for each engine it weighs, then the
//! two again for the one it picked) before it started the App Server for the one answer it wanted: five or more
//! short codex.exe for each account read, 43 in the 40 seconds the cards were opened on the maintainer's PC.
//!
//! Here the Backend [`super::inuse::backend`] made is kept for [`KEPT_FOR`] with what it was found from (the
//! installation, its `codex_exe` setting, CODEX_AR_CODEX_EXE, the Codex home, the Codex the watcher told, the product's
//! version) and the stamp (size, written) of the codex.exe it drives. Within that time and while all of them are the
//! same, a request gets a [`car_codex::transport::Backend::checked_copy`] of it: the official location asked again,
//! no `--version` and no `queue --help` started. Anything else - a new stamp, another setting, the time run out, a
//! copy whose check fails - finds and checks Codex as before, so every answer and every refusal is the one the
//! uncached path gives. Only a Backend that passed is kept; a refusal is never kept. What each card shows is still
//! read from Codex every time (the App Server's own answer is never kept here).

use std::path::Path;
use std::sync::{Mutex, PoisonError};
use std::time::{Duration, Instant};

use car_codex::transport::Backend;

use super::inuse::{self, BackendError, Discovery};

/// How long a found and checked Codex is handed out again.
pub const KEPT_FOR: Duration = Duration::from_secs(30);
/// At most this many installations' Codex are kept (a process of the Dashboard's has one).
const AT_MOST: usize = 4;

struct Kept {
    key: String,
    stamp: (u64, Option<std::time::SystemTime>),
    at: Instant,
    backend: Backend,
}

static KEPT: Mutex<Vec<Kept>> = Mutex::new(Vec::new());

fn kept() -> std::sync::MutexGuard<'static, Vec<Kept>> {
    KEPT.lock().unwrap_or_else(PoisonError::into_inner)
}

/// The engine file's stamp: its size and when it was written, or none where it cannot be read.
fn stamp(exe: &str) -> Option<(u64, Option<std::time::SystemTime>)> {
    let found = std::fs::metadata(exe).ok()?;
    Some((found.len(), found.modified().ok()))
}

/// Everything [`inuse::backend`] finds Codex from that can change between two requests without the engine file
/// changing, written out.
fn key(installation: Option<&str>, settings_file: Option<&Path>, world: &Discovery) -> String {
    let home = car_config::codex::codex_home(world.env, world.os);
    format!(
        "{:?}",
        (
            installation.map(str::to_lowercase),
            settings_file.map(|file| file.to_string_lossy().to_lowercase()),
            inuse::told(installation),
            installation.and(inuse::pinned(settings_file)),
            (world.env)(car_config::paths::ENV_CODEX_EXE),
            home,
            &world.product_version,
        )
    )
}

/// [`inuse::backend`], the Backend kept for [`KEPT_FOR`] and copied while nothing it was found from changed. `now` is
/// the caller's clock (`Instant::now()` in the product).
pub fn backend(
    installation: Option<&str>,
    settings_file: Option<&Path>,
    world: &Discovery,
    now: Instant,
) -> Result<Backend, BackendError> {
    let key = key(installation, settings_file, world);
    let copy = {
        let mut held = kept();
        held.retain(|each| {
            now.checked_duration_since(each.at)
                .is_some_and(|age| age < KEPT_FOR)
        });
        held.iter()
            .find(|each| each.key == key && stamp(&each.backend.codex_exe) == Some(each.stamp))
            .map(|each| each.backend.checked_copy(None))
    };
    if let Some(mut copy) = copy {
        if copy.compatible().is_ok() {
            return Ok(copy);
        }
        kept().retain(|each| each.key != key);
    }
    let made = inuse::backend(installation, settings_file, world)?;
    if let Some(found) = stamp(&made.codex_exe) {
        let mut held = kept();
        held.retain(|each| each.key != key);
        if held.len() >= AT_MOST {
            held.remove(0);
        }
        held.push(Kept {
            key,
            stamp: found,
            at: now,
            backend: made.checked_copy(None),
        });
    }
    Ok(made)
}

/// `act` with the live discovery (seat usagecache, moved from `engine::usage::system_backend`): this machine, this
/// process's environment, the version of the product this executable belongs to (`config.version()`: the manifest at
/// `app`, never `app\bin`, where none is - seat smallbeh).
pub fn live<T>(act: impl FnOnce(&Discovery) -> T) -> T {
    #[derive(Debug)]
    struct Links;
    impl car_config::Links for Links {
        fn is_symlink(&self, path: &Path) -> bool {
            car_platform::links::is_symlink(path)
        }
    }
    let os = car_config::Os::here(false, std::sync::Arc::new(Links));
    let env = |name: &str| std::env::var(name).ok();
    act(&Discovery {
        system: std::sync::Arc::new(car_codex::system::Platform::new()),
        env: &env,
        os: &os,
        product_version: crate::product::version(),
    })
}

/// The soak probe's look: how many found Codexes are kept.
#[cfg(feature = "soak-probe")]
pub(crate) fn probe_kept() -> usize {
    kept().len()
}

/// Forget every kept Codex (for tests, and wherever a new process is stood for).
pub fn forget() {
    kept().clear();
}
