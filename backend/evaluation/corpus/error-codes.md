# Conveyor controller error codes

Reference for field engineers working on the HX series.

## HX-1102

Motor temperature above 85 degrees Celsius. The controller reduces the speed by half. Clean the fan filter and check the ambient temperature. The code clears itself below 70 degrees.

## HX-1107

Encoder signal lost for more than 200 milliseconds. The belt stops immediately. Reseat connector J4 and inspect the cable for damage. Replace the encoder, part number 88-2041, if the fault returns.

## HX-2210

Emergency stop circuit open. Check that every red push button is released and that the light curtain is free. The controller must be reset with the key switch on the cabinet. A remote reset is blocked on purpose.

## HX-2214

Safety relay test failed. Take the line out of service. Only a certified technician may replace the relay. Record the replacement in the safety log.

## HX-3301

Communication with the fleet server lost for more than 60 seconds. The belt keeps running with its last settings. Check the network switch and the certificate date. An expired certificate is the most common cause.

## HX-3307

Firmware signature invalid. The controller refuses to start the update and stays on the old version. Download the package again from the partner portal and compare the checksum.

## HX-4005

Battery of the real-time clock is low. Replace the CR2032 cell within 14 days. Log timestamps are wrong once the cell is empty.
