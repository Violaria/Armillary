"""Local settlement journal. Only confirmed payments and refunds affect totals."""

import sqlite3
from datetime import date, timedelta

Schema = """
CREATE TABLE Payments (
 Ref TEXT PRIMARY KEY, Day TEXT NOT NULL, Slot TEXT NOT NULL, Category TEXT NOT NULL,
 Merchant TEXT NOT NULL, Dish TEXT NOT NULL, Details TEXT NOT NULL, Total INTEGER NOT NULL CHECK (Total>0)
);
CREATE TABLE Feedback (Ref TEXT PRIMARY KEY REFERENCES Payments, Comment TEXT NOT NULL, Score INTEGER);
CREATE TABLE Refunds (
 RefundRef TEXT PRIMARY KEY, Ref TEXT NOT NULL REFERENCES Payments, Day TEXT NOT NULL, Fen INTEGER NOT NULL CHECK (Fen>0)
);
"""


def connect(path, mode='ro'):
    db = sqlite3.connect(path.as_uri() + '?mode=' + mode, uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA trusted_schema=OFF')
    return db


def record(db, fields):
    date.fromisoformat(fields['Day'])
    key = (fields['Ref'],)
    prior = db.execute('SELECT * FROM Payments WHERE Ref=?', key).fetchone()
    if prior:
        return {'State': 'Recorded' if dict(prior) == fields else 'Conflict'}
    db.execute('INSERT INTO Payments VALUES (:Ref,:Day,:Slot,:Category,:Merchant,:Dish,:Details,:Total)', fields)
    return {'State': 'Recorded'}


def update(db, name, args):
    db.execute('BEGIN IMMEDIATE')
    if name == 'RecordExpense':
        return record(db, args)
    ref = args['Ref']
    paid = db.execute('SELECT * FROM Payments WHERE Ref=?', (ref,)).fetchone()
    if not paid:
        return {'State': 'MissingReceipt'}
    if name == 'MealFeedback':
        if paid['Category'] not in ('Delivery', 'Restaurant', 'Milk'):
            return {'State': 'NotMeal'}
        db.execute(
            'INSERT INTO Feedback VALUES (?,?,?) ON CONFLICT(Ref) DO UPDATE SET Comment=excluded.Comment, Score=COALESCE(excluded.Score,Feedback.Score)',
            (ref, args['Comment'], args.get('Score')),
        )
        return {'State': 'Recorded'}
    if name != 'RecordRefund':
        raise ValueError('InvalidOperation')
    date.fromisoformat(args['Day'])
    prior = db.execute('SELECT * FROM Refunds WHERE RefundRef=?', (args['RefundRef'],)).fetchone()
    if prior:
        return {'State': 'Recorded' if dict(prior) == args else 'Conflict'}
    total = db.execute('SELECT COALESCE(SUM(Fen),0) FROM Refunds WHERE Ref=?', (ref,)).fetchone()[0]
    if total + args['Fen'] > paid['Total'] or args['Day'] < paid['Day']:
        return {'State': 'InvalidRefund'}
    db.execute('INSERT INTO Refunds VALUES (:RefundRef,:Ref,:Day,:Fen)', args)
    return {'State': 'Recorded'}


def history(db, day):
    start = (date.fromisoformat(day) - timedelta(days=6)).isoformat()
    rows = db.execute(
        """SELECT P.Ref, Day, Merchant, Dish, Details, Score, Comment FROM Payments P
       LEFT JOIN Feedback USING (Ref) WHERE Day<=? AND Category IN ('Delivery','Restaurant','Milk')
       ORDER BY Day DESC, P.rowid DESC LIMIT 128""",
        (day,),
    ).fetchall()
    items = []
    for row in rows:
        item = {'Dish': row['Dish'], 'Recent': row['Day'] >= start}
        if row['Score'] is not None:
            item['Score'] = row['Score']
        items.append(item)
    return {
        'History': items,
        'Meals': [dict(row) for row in rows[:12]],
        'Pending': [row['Ref'] for row in rows if row['Comment'] is None][:12],
    }


def monthly(db, month):
    totals = {}
    net = 0
    for row in db.execute(
        """SELECT Category, SUM(Paid), SUM(Refund) FROM
      (SELECT Category,Total Paid,0 Refund FROM Payments WHERE substr(Day,1,7)=?
       UNION ALL SELECT Category,0,Fen FROM Refunds R JOIN Payments P USING(Ref) WHERE substr(R.Day,1,7)=?)
      GROUP BY Category""",
        (month, month),
    ):
        category, paid, refund = row
        totals[category] = {'Paid': paid, 'Refund': refund, 'Net': paid - refund}
        if category in ('Delivery', 'Restaurant', 'Milk'):
            net += paid - refund
    return {'Month': month, 'Unit': 'Fen', 'FoodNet': net, 'Categories': totals}
