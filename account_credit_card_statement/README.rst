======================
Credit Card Statements
======================

Keep the credit card statements a bank sends: the PDF, the header values
and one line per transaction.

A statement is a plain record. It makes no journal entry and reconciles
nothing.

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

A line can also hold the original amount of a purchase made in another
currency, its installment (for example 3 of 6) and the card it belongs to,
for statements that list several cards.

Access
======

* *Accountant*: create, change and delete statements.
* *Billing* and *Read-only*: read them.
