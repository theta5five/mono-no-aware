-- Some banks shorten "transfer" to TFR. Only where the words are still the ones the app came with
UPDATE transfer_rule SET words=words || ', tfr' WHERE words='transfer, xfer, autopay, auto pay, thank you, epayment, e-payment, card payment, payment received, crd pmt';
