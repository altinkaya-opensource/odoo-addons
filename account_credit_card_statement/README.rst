======================
Credit Card Statements
======================

Keep the credit card statements a bank sends: the PDF, the header values
and one line per transaction, and create the supplier payments of the
lines.

Usage
=====

#. Go to *Accounting > Accounting > Credit Card Statements*.
#. Create a statement, upload its PDF and enter the header: card number,
   statement date, due date, previous balance and statement balance.
#. Enter one line per transaction. A purchase is positive; a payment or a
   refund is negative. The debt carried over from the previous statement is
   the *Previous Balance* of the header, not a line.

*Computed Balance* is the previous balance plus the lines. *Difference* is
the statement balance minus the computed balance: it is zero when the lines
add up to the statement, and the form warns when they do not.

The balances and the line amounts are in the company currency: a statement
has no currency of its own. A line can also hold the original amount and
currency of a purchase made in another currency, so one statement can list
purchases in several currencies. A line also holds its installment (for
example 3 of 6) and the card it belongs to, for statements that list several
cards.

Payments
========

Set the *Journal* of the statement to the journal of the card and the
*Supplier* of each purchase or refund line, then press *Create Payments*.
Every line that has a supplier and no payment yet gets a posted supplier
payment in that journal, linked on the line:

* a purchase is a payment sent, a refund a payment received;
* the amount is the line amount in the company currency, or the original
  amount in its own currency when the line has one and that currency is
  active;
* the date is the line date, or the statement date when the line is dated
  more than a month before it, as some banks print the day of the purchase
  on every installment;
* the label is the line description, with the installment when it has one.

A line without a supplier gets no payment: the payment made to the card,
interest and fees. The payments are not reconciled with the bills.

A line that has a payment cannot be deleted, and neither can its
statement: delete the payment first.

Access
======

The access is the same as the bank statement of the *Invoicing* app, rights
and record rules alike:

* *Accountant*: create, change and delete statements.
* *Billing* and *Read-only*: read them.
