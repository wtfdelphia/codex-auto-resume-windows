//! How `engine::usagestop` keeps what it remembers of a stop by its record: short lists in the order first met, as
//! Python's dicts keep them. Split out of usagestop.rs (I15).

use car_machine::json::Value;

/// Python's `==`.
pub(super) fn eq(one: &Value, other: &Value) -> bool {
    car_machine::pyval::eq(one, other)
}

/// What `list` keeps under `key`.
pub(super) fn find<'a, T>(list: &'a [(Value, T)], key: &Value) -> Option<&'a T> {
    list.iter()
        .find(|(held, _)| eq(held, key))
        .map(|(_, found)| found)
}

/// Keeps `value` under `key`, in the place it had.
pub(super) fn put<T>(list: &mut Vec<(Value, T)>, key: &Value, value: T) {
    match list.iter_mut().find(|(held, _)| eq(held, key)) {
        Some(slot) => slot.1 = value,
        None => list.push((key.clone(), value)),
    }
}

/// Takes away what `list` keeps under `key`.
pub(super) fn pop<T>(list: &mut Vec<(Value, T)>, key: &Value) -> Option<T> {
    let at = list.iter().position(|(held, _)| eq(held, key))?;
    Some(list.remove(at).1)
}

/// Forgets every entry whose record is not one of `going`.
pub(super) fn forget<T>(list: &mut Vec<(Value, T)>, going: &[Value]) {
    list.retain(|(held, _)| going.iter().any(|each| eq(each, held)));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_is_kept_of_a_finished_record_is_forgotten_and_the_rest_keeps_its_place() {
        let key = |name: &str| Value::from(name);
        let mut kept = Vec::new();
        for at in 0..500 {
            put(&mut kept, &key(&format!("record-{at}")), at);
        }
        put(&mut kept, &key("record-7"), 700);
        assert_eq!(kept.len(), 500);
        let going = [key("record-9"), key("record-7"), key("never-kept")];
        forget(&mut kept, &going);
        assert_eq!(kept.len(), 2);
        assert_eq!(kept[0].1, 700, "in the order first met");
        assert_eq!(find(&kept, &key("record-9")), Some(&9));
        forget(&mut kept, &[]);
        assert!(kept.is_empty());
    }
}
