//! The soak's memory probe (seat soakmem), built only with the feature `soak-probe`: what SQLite holds.
//!
//! Never in a shipped build. `sqlite3_memory_used` and its high-water mark are every connection's of this process
//! together (the state's, and each short read of Codex's databases); `cache_used` is one connection's page cache.

use rusqlite::ffi;

use crate::session::Store;

/// (bytes SQLite holds now, the most it has held since the last call) for the whole process: the high-water mark is
/// reset to what is held now.
pub fn sqlite_memory() -> (i64, i64) {
    // SAFETY: both read SQLite's own counters; the argument resets the mark.
    unsafe { (ffi::sqlite3_memory_used(), ffi::sqlite3_memory_highwater(1)) }
}

/// The bytes `connection` holds in its page caches (`SQLITE_DBSTATUS_CACHE_USED`): its own file's and every attached one's.
pub fn cache_used(connection: &rusqlite::Connection) -> Option<i64> {
    let (mut now, mut high) = (0, 0);
    // SAFETY: the handle of an open connection, borrowed for the call; the two integers are ours.
    let asked = unsafe {
        ffi::sqlite3_db_status(
            connection.handle(),
            ffi::SQLITE_DBSTATUS_CACHE_USED,
            &mut now,
            &mut high,
            0,
        )
    };
    (asked == ffi::SQLITE_OK).then_some(i64::from(now))
}

impl Store {
    /// The bytes this store's connection holds in its page caches ([`cache_used`]), or None when closed.
    pub fn cache_used(&self) -> Option<i64> {
        cache_used(self.connection_if_open()?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_counters_answer() {
        let (used, high) = sqlite_memory();
        assert!(used >= 0 && high >= 0);
    }
}
