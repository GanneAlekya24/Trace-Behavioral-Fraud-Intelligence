"""Turn an investigator's 'confirm' into a fraud label that the detection engine learns from."""
from sqlalchemy import Connection, text


def record_confirmed_fraud(c: Connection, case_id: int) -> int:
    """Label every alerted transaction in the case as fraud.

    The data is simulated, so we pretend the investigator decided one day after the last alert.
    With real data, replace that expression with now().
    """
    return c.execute(text("""insert into fraud_confirmations (txn_id, confirmed_at, source)
        select a.txn_id, k.last_alert_ts + interval '1 day', 'investigator'
        from case_alerts a join cases k using (case_id) where k.case_id = :i
        on conflict (txn_id) do nothing"""), {"i": case_id}).rowcount
