//! Seat sqlcache: the state connection keeps at most 256 KiB of pages (`session::CACHE_SIZE_KIB`), and nothing it
//! answers changes. Each test runs the product's `connect` and, beside it, a connection opened the way v0.6.26's Python
//! does (SQLite's default cache), so a cap that is gone, or one that changed a row or an error, fails here.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use car_machine::json::Value;
use car_store::session::{BUSY_TIMEOUT, CACHE_SIZE_KIB, Links, cap_page_cache, connect};
use car_store::{Options, Store};
use rusqlite::{Connection, OpenFlags, ffi};

const NOW: f64 = 1_700_000_100.0;
/// SQLite's own default (`SQLITE_DEFAULT_CACHE_SIZE`), which Python's connection keeps.
const DEFAULT_CACHE_SIZE: i64 = -2000;

fn scratch(name: &str) -> PathBuf {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let folder = std::env::temp_dir().join(format!(
        "car-sqlcache-test-{}-{}-{name}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let _ = std::fs::remove_dir_all(&folder);
    std::fs::create_dir_all(&folder).unwrap();
    folder
}

/// A scratch folder, removed when dropped (after the connections declared below it).
struct Folder(PathBuf);

impl Folder {
    fn new(name: &str) -> Folder {
        Folder(scratch(name))
    }
    fn file(&self) -> PathBuf {
        self.0.join("state.sqlite")
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

struct StdLinks;

impl Links for StdLinks {
    fn is_symlink(&self, path: &Path) -> bool {
        std::fs::symlink_metadata(path).is_ok_and(|found| found.file_type().is_symlink())
    }
}

/// What `sqlite3.connect(path, timeout=10, isolation_level=None)` gives: SQLite's default cache.
fn python_way(path: &Path) -> Connection {
    let flags = OpenFlags::SQLITE_OPEN_READ_WRITE
        | OpenFlags::SQLITE_OPEN_CREATE
        | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    let connection = Connection::open_with_flags(path, flags).unwrap();
    connection.busy_timeout(BUSY_TIMEOUT).unwrap();
    connection
}

fn cache_size(connection: &Connection) -> i64 {
    connection
        .query_row("PRAGMA cache_size", [], |row| row.get(0))
        .unwrap()
}

/// The bytes of pages this connection holds now (`SQLITE_DBSTATUS_CACHE_USED`).
fn cache_used(connection: &Connection) -> i64 {
    let (mut now, mut high) = (0, 0);
    // SAFETY: the handle of a connection open in this test; the two integers are ours.
    let asked = unsafe {
        ffi::sqlite3_db_status(
            connection.handle(),
            ffi::SQLITE_DBSTATUS_CACHE_USED,
            &mut now,
            &mut high,
            0,
        )
    };
    assert_eq!(asked, ffi::SQLITE_OK);
    i64::from(now)
}

/// About `megabytes` MB in a table of 3,000-byte rows (one page each), written in one transaction on `connection`.
fn fill(connection: &Connection, megabytes: usize) {
    connection
        .execute_batch(
            "CREATE TABLE IF NOT EXISTS big (id INTEGER PRIMARY KEY, body BLOB NOT NULL)",
        )
        .unwrap();
    connection.execute_batch("BEGIN IMMEDIATE").unwrap();
    let mut insert = connection
        .prepare("INSERT INTO big (body) VALUES (?1)")
        .unwrap();
    for index in 0..megabytes * 350 {
        insert.execute([vec![(index % 251) as u8; 3000]]).unwrap();
    }
    drop(insert);
    connection.execute_batch("COMMIT").unwrap();
}

/// A whole-table read: (rows, bytes of body).
fn read_whole(connection: &Connection) -> (i64, i64) {
    connection
        .query_row("SELECT COUNT(*), SUM(LENGTH(body)) FROM big", [], |row| {
            Ok((row.get(0)?, row.get(1)?))
        })
        .unwrap()
}

#[test]
fn a_store_opened_the_products_way_reports_the_capped_cache() {
    let folder = Folder::new("pragma");
    let store = Store::open_with(
        &folder.0,
        Options {
            migrate: false,
            check: true,
            clock: Box::new(|| NOW),
            links: Arc::new(StdLinks),
        },
    )
    .expect("opens");
    assert_eq!(CACHE_SIZE_KIB, 256);
    assert_eq!(
        store.pragma("cache_size").unwrap(),
        Value::from(-256i64),
        "the state connection's cache_size"
    );
    // The rest of the open is as it was: only the cache differs from Python's connection.
    assert_eq!(
        store.pragma("busy_timeout").unwrap(),
        Value::from(10_000i64)
    );
    assert_eq!(store.pragma("foreign_keys").unwrap(), Value::from(1i64));
    assert_eq!(store.pragma("synchronous").unwrap(), Value::from(2i64));
    assert_eq!(store.pragma("journal_mode").unwrap(), Value::from("delete"));
    drop(store);
    // `connect` itself (the downgrade, the legacy import and the harness's reads open through it) and Python's way.
    let mine = connect(&folder.file()).unwrap();
    assert_eq!(cache_size(&mine), -256);
    assert_eq!(cache_size(&python_way(&folder.file())), DEFAULT_CACHE_SIZE);
    // A setting of the connection: the file does not carry it to the next one, and holds nothing of it.
    drop(mine);
    assert_eq!(cache_size(&python_way(&folder.file())), DEFAULT_CACHE_SIZE);
}

#[test]
fn a_state_well_past_a_megabyte_read_whole_holds_a_small_multiple_of_the_cap() {
    let folder = Folder::new("held");
    let capped = connect(&folder.file()).unwrap();
    fill(&capped, 3);
    let size = std::fs::metadata(folder.file()).unwrap().len();
    assert!(size > 2_000_000, "the state is {size} bytes");
    let cap = CACHE_SIZE_KIB * 1024;

    let rows = read_whole(&capped);
    let held = cache_used(&capped);
    assert!(
        held <= 2 * cap,
        "a cache of {held} bytes holds more than twice its {cap}-byte cap after a whole-table read"
    );

    // The same read on a connection of Python's kind holds most of the file: this is what the cap is for.
    let default = python_way(&folder.file());
    assert_eq!(read_whole(&default), rows, "the same rows");
    let default_held = cache_used(&default);
    assert!(
        default_held > 4 * held && default_held > 4 * cap,
        "the default cache holds {default_held} bytes against the capped {held}"
    );
}

fn count(connection: &Connection) -> Result<i64, String> {
    connection
        .query_row("SELECT COUNT(*) FROM big", [], |row| row.get(0))
        .map_err(|error| error.to_string())
}

/// What a second connection (no wait on a lock) sees of one write transaction of `rows` rows (a page each) on the first:
/// (its count at the end of the transaction, its count after the commit, the writer's own count, the pages the writer's
/// cache holds after the commit).
type Seen = (Result<i64, String>, Result<i64, String>, i64, i64);

fn one_transaction(open: &dyn Fn(&Path) -> Connection, rows: usize) -> Seen {
    let folder = Folder::new("two");
    let writer = open(&folder.file());
    writer
        .execute_batch("CREATE TABLE big (id INTEGER PRIMARY KEY, body BLOB NOT NULL)")
        .unwrap();
    {
        let mut insert = writer
            .prepare("INSERT INTO big (body) VALUES (?1)")
            .unwrap();
        for _ in 0..10 {
            insert.execute([vec![1u8; 3000]]).unwrap();
        }
    }
    let reader = open(&folder.file());
    reader.busy_timeout(Duration::from_millis(0)).unwrap();
    writer.execute_batch("BEGIN IMMEDIATE").unwrap();
    {
        let mut insert = writer
            .prepare("INSERT INTO big (body) VALUES (?1)")
            .unwrap();
        for _ in 0..rows {
            insert.execute([vec![2u8; 3000]]).unwrap();
        }
    }
    let during = count(&reader);
    writer.execute_batch("COMMIT").unwrap();
    (
        during,
        count(&reader),
        count(&writer).unwrap(),
        cache_used(&writer),
    )
}

/// The sizes that matter: inside the cap (under 64 pages), between the cap and the default's spill point, page by page
/// around that point (433 pages on SQLite 3.54.1), and well past it.
fn sizes() -> Vec<usize> {
    let mut sizes = vec![1, 10, 30, 60, 63, 64, 65, 70, 100, 200, 300, 400, 420];
    sizes.extend(425..=442);
    sizes.extend([450, 480, 600, 900]);
    sizes
}

#[test]
fn a_transaction_of_any_size_gives_the_other_connection_what_it_gives_beside_the_default_cache() {
    let mut locked_from = None;
    for rows in sizes() {
        let capped = one_transaction(&|path| connect(path).unwrap(), rows);
        let python = one_transaction(&python_way, rows);
        assert_eq!(
            (&capped.0, &capped.1, capped.2),
            (&python.0, &python.1, python.2),
            "a transaction of {rows} rows: the reader's look at its end, after the commit, and the writer's count"
        );
        // Every row is there after the commit, and a read during the transaction is the old rows or a refusal.
        assert_eq!(
            (&capped.1, capped.2),
            (&Ok(10 + rows as i64), 10 + rows as i64)
        );
        match &capped.0 {
            Ok(10) => assert!(
                locked_from.is_none(),
                "{rows} rows read again after a refusal"
            ),
            Err(text) => {
                assert_eq!(text, "database is locked");
                locked_from.get_or_insert(rows);
            }
            other => panic!("{rows} rows: a reader saw {other:?}"),
        }
    }
    // The boundary is found and is the default's (433 pages), not the cap's (64): the sweep crossed it.
    let from = locked_from.expect("a transaction past the spill point locks the reader out");
    assert!((425..=442).contains(&from), "locked from {from} rows");
}

#[test]
fn the_cache_a_large_transaction_left_is_given_back_after_its_commit() {
    let cap = CACHE_SIZE_KIB * 1024;
    let capped = one_transaction(&|path| connect(path).unwrap(), 900);
    let python = one_transaction(&python_way, 900);
    assert!(
        capped.3 <= 2 * cap,
        "after the commit the capped cache holds {} bytes against a cap of {cap}",
        capped.3
    );
    assert!(
        python.3 > 4 * capped.3,
        "the default cache holds {} after the same commit",
        python.3
    );
}

#[test]
fn an_attached_file_is_capped_by_its_schema_name() {
    let folder = Folder::new("attached");
    let connection = python_way(&folder.file());
    let other = folder.0.join("advanced.sqlite");
    connection
        .execute(
            "ATTACH DATABASE ?1 AS \"adv\"",
            [other.to_string_lossy().as_ref()],
        )
        .unwrap();
    let size = |schema: &str| -> i64 {
        connection
            .query_row(&format!("PRAGMA \"{schema}\".cache_size"), [], |row| {
                row.get(0)
            })
            .unwrap()
    };
    assert_eq!(
        (size("main"), size("adv")),
        (DEFAULT_CACHE_SIZE, DEFAULT_CACHE_SIZE)
    );
    cap_page_cache(&connection, "adv").unwrap();
    assert_eq!(
        (size("main"), size("adv")),
        (DEFAULT_CACHE_SIZE, -256),
        "only the one it was told"
    );
    cap_page_cache(&connection, "main").unwrap();
    assert_eq!(size("main"), -256);
}
