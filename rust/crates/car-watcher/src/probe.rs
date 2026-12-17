//! The soak's memory probe (seat soakmem), built only with the feature `soak-probe`; never in a shipped build (car-host's
//! `abi_exports` reads the release DLL for the variable below).
//!
//! With `CAR_SOAK_PROBE` naming a file, the watch loop appends one JSON line to it after a tick, at most every
//! [`EVERY`]: the private bytes Windows counts for this process, the bytes Rust holds now (a counting allocator over
//! `System`, the blocks, every allocation so far, the most held at once and the largest block since the last line), what
//! SQLite holds (all connections, its high-water mark since the last line, the
//! state connection's page cache), every heap's `HeapSummary` (the process heap first), the address space by kind (private,
//! mapped, image: allocations, committed, writable-committed) and the 64 private or mapped allocations with most
//! writable-committed (kind, base, bytes, span), and the size of every long-lived
//! collection of the engine and of car-codex's caches. Numbers and field names only: no id, no text, no path.

use std::alloc::{GlobalAlloc, Layout, System};
use std::fmt::Write as _;
use std::io::Write as _;
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

/// The least time between two lines.
pub const EVERY: Duration = Duration::from_secs(30);
/// The variable naming the probe's file.
pub const VARIABLE: &str = "CAR_SOAK_PROBE";

static LIVE: AtomicUsize = AtomicUsize::new(0);
static BLOCKS: AtomicUsize = AtomicUsize::new(0);
static ALLOCATIONS: AtomicU64 = AtomicU64::new(0);
/// The most bytes held at once, and the largest one block asked for, since the last line.
static PEAK: AtomicUsize = AtomicUsize::new(0);
static LARGEST: AtomicUsize = AtomicUsize::new(0);

/// `System`, counted.
pub struct Counting;

// SAFETY: every call is `System`'s own; the counters only add and subtract the sizes `System` was asked for.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: the caller's layout, passed on.
        let block = unsafe { System.alloc(layout) };
        if !block.is_null() {
            took(layout.size());
        }
        block
    }
    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        // SAFETY: as above.
        let block = unsafe { System.alloc_zeroed(layout) };
        if !block.is_null() {
            took(layout.size());
        }
        block
    }
    unsafe fn dealloc(&self, block: *mut u8, layout: Layout) {
        // SAFETY: a block this allocator gave, with its layout.
        unsafe { System.dealloc(block, layout) };
        LIVE.fetch_sub(layout.size(), Ordering::Relaxed);
        BLOCKS.fetch_sub(1, Ordering::Relaxed);
    }
    unsafe fn realloc(&self, block: *mut u8, layout: Layout, size: usize) -> *mut u8 {
        // SAFETY: as above.
        let moved = unsafe { System.realloc(block, layout, size) };
        if !moved.is_null() {
            let now = LIVE.fetch_add(size, Ordering::Relaxed) + size;
            PEAK.fetch_max(now, Ordering::Relaxed);
            LARGEST.fetch_max(size, Ordering::Relaxed);
            LIVE.fetch_sub(layout.size(), Ordering::Relaxed);
            ALLOCATIONS.fetch_add(1, Ordering::Relaxed);
        }
        moved
    }
}

fn took(size: usize) {
    let now = LIVE.fetch_add(size, Ordering::Relaxed) + size;
    PEAK.fetch_max(now, Ordering::Relaxed);
    LARGEST.fetch_max(size, Ordering::Relaxed);
    BLOCKS.fetch_add(1, Ordering::Relaxed);
    ALLOCATIONS.fetch_add(1, Ordering::Relaxed);
}

#[global_allocator]
static COUNTING: Counting = Counting;

/// (bytes Rust holds, blocks, allocations so far).
pub fn rust_heap() -> (usize, usize, u64) {
    (
        LIVE.load(Ordering::Relaxed),
        BLOCKS.load(Ordering::Relaxed),
        ALLOCATIONS.load(Ordering::Relaxed),
    )
}

/// What another edition's plug holds, by name: asked at each line, beside the engine's own sizes (seat advmem).
pub type More = Box<dyn Fn() -> Vec<(&'static str, usize)> + Send>;

static MORE: Mutex<Option<More>> = Mutex::new(None);

/// From now on each line carries what `look` answers too (the advanced edition's collections and its state's cache).
pub fn more(look: More) {
    *MORE.lock().unwrap_or_else(|held| held.into_inner()) = Some(look);
}

struct Last {
    origin: Instant,
    written: Option<Instant>,
}

static LAST: Mutex<Option<Last>> = Mutex::new(None);

/// After a tick: one line, if the variable names a file and [`EVERY`] has passed since the last.
pub fn after_tick(sizes: &[(&'static str, usize)], store: &car_store::Store) {
    let Some(path) = std::env::var_os(VARIABLE).filter(|value| !value.is_empty()) else {
        return;
    };
    let now = Instant::now();
    let t = {
        let mut held = LAST.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let last = held.get_or_insert(Last {
            origin: now,
            written: None,
        });
        if last.written.is_some_and(|at| now - at < EVERY) {
            return;
        }
        last.written = Some(now);
        (now - last.origin).as_secs_f64()
    };
    let line = line(t, sizes, store);
    if let Ok(mut file) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
    {
        let _ = file.write_all(line.as_bytes());
    }
}

fn line(t: f64, sizes: &[(&'static str, usize)], store: &car_store::Store) -> String {
    let (live, blocks, allocations) = rust_heap();
    let peak = PEAK.swap(live, Ordering::Relaxed).max(live);
    let largest = LARGEST.swap(0, Ordering::Relaxed);
    let (sqlite, sqlite_high) = car_store::memprobe::sqlite_memory();
    let private = car_platform::ownprocess::memory().map_or(-1, |(now, _)| now as i64);
    let cache = store
        .cache_used()
        .map_or_else(|| "null".to_owned(), |bytes| bytes.to_string());
    let mut text = format!(
        "{{\"t\": {t:.1}, \"private\": {private}, \"rust_live\": {live}, \"rust_blocks\": {blocks}, \
         \"rust_allocations\": {allocations}, \"rust_peak\": {peak}, \"rust_largest\": {largest}, \"sqlite_used\": {sqlite}, \"sqlite_high\": {sqlite_high}, \
         \"store_cache\": {cache}, \"heaps\": ["
    );
    for (at, (allocated, committed, reserved)) in
        car_platform::memprobe::heaps().into_iter().enumerate()
    {
        let _ = write!(
            text,
            "{}[{allocated}, {committed}, {reserved}]",
            if at == 0 { "" } else { ", " }
        );
    }
    use car_platform::memprobe::{IMAGE, MAPPED, PRIVATE};
    let space = car_platform::memprobe::allocations();
    text.push_str("], \"space\": {");
    for (at, (name, kind)) in [("private", PRIVATE), ("mapped", MAPPED), ("image", IMAGE)]
        .into_iter()
        .enumerate()
    {
        let of_kind = space.iter().filter(|each| each.kind == kind);
        let (count, committed, writable) = of_kind.fold((0u64, 0u64, 0u64), |sum, each| {
            (sum.0 + 1, sum.1 + each.committed, sum.2 + each.writable)
        });
        let _ = write!(
            text,
            "{}\"{name}\": [{count}, {committed}, {writable}]",
            if at == 0 { "" } else { ", " }
        );
    }
    let mut biggest: Vec<_> = space
        .iter()
        .filter(|each| each.kind != IMAGE && each.writable > 0)
        .collect();
    biggest.sort_by_key(|each| std::cmp::Reverse(each.writable));
    text.push_str("}, \"largest_writable\": [");
    for (at, each) in biggest.iter().take(64).enumerate() {
        let _ = write!(
            text,
            "{}[{}, {}, {}, {}]",
            if at == 0 { "" } else { ", " },
            each.kind,
            each.base,
            each.writable,
            each.span
        );
    }
    text.push_str("], \"sizes\": {");
    let codex = car_codex::rollout::probe_sizes();
    let memories = [("chain_memories", car_codex::chains::probe_memories())];
    let more = MORE
        .lock()
        .unwrap_or_else(|held| held.into_inner())
        .as_ref()
        .map_or_else(Vec::new, |look| look());
    for (at, (name, count)) in sizes
        .iter()
        .chain(codex.iter())
        .chain(memories.iter())
        .chain(more.iter())
        .enumerate()
    {
        let _ = write!(
            text,
            "{}\"{name}\": {count}",
            if at == 0 { "" } else { ", " }
        );
    }
    text.push_str("}}\n");
    text
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_allocator_counts_what_is_held() {
        let before = rust_heap();
        let held = vec![1u8; 1 << 20];
        let during = rust_heap();
        assert!(
            during.0 >= before.0 + (1 << 20) - 4096,
            "{before:?} -> {during:?}"
        );
        assert!(during.2 > before.2);
        drop(held);
    }
}
