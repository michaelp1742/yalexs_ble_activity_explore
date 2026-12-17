# Yale Access Bluetooth Activity Explore

A custom integration that shows each record of a Yale or August lock's activity log in Home Assistant in three ways, so that you can compare them: an event entity, a logbook line, and a sensor for each state field.

It can run beside `yalexs_ble_activity`. Like `yalexs_ble_activity`, it receives the records that yalexs-ble reads from the lock. A record read in Home Assistant never reaches the Yale Home or August app's activity feed or the cloud.

## Installation

With [HACS](https://hacs.xyz/):

1. In HACS, open the menu at the top right and pick **Custom repositories**.
2. Add `https://github.com/michaelp1742/yalexs_ble_activity_explore` with the type **Integration**.
3. Find **Yale Access Bluetooth Activity Explore** in HACS, download it, and restart Home Assistant.

Without HACS, copy `custom_components/yalexs_ble_activity_explore` into the `custom_components` folder of your Home Assistant configuration, then restart Home Assistant.

This integration installs `yalexs-ble-activity-log` 0.2.0, which decodes the lock's log records, from the wheel of its pre-release `v0.2.0`.

Both ways need yalexs-ble build 4, installed in the Python environment that Home Assistant runs in from `https://github.com/michaelp1742/yalexs-ble/releases/download/test-build-20261216-b4/yalexs_ble-10.0.0%2Bbuild4.g72cbedee-py3-none-any.whl`. At each start, Home Assistant installs the yalexs-ble version that Yale Access Bluetooth pins, in place of any other. Build 4 stays installed across restarts with [ha-yalexs-ble](https://github.com/Yale-Libs/ha-yalexs-ble), Yale Access Bluetooth as a custom integration whose requirement admits build 4, or when Home Assistant runs with `--skip-pip-packages yalexs-ble`.

## Setup

1. Set up the lock in Yale Access Bluetooth (`yalexs_ble`).
2. Install this integration, as [Installation](#installation) says.
3. Add Yale Access Bluetooth Activity Explore and pick the lock. Each lock gets one entry.
4. In the entry's options, turn on **Publish the lock's activity**. It is off when the entry is added, and the integration reads nothing while it is off. The integration's device and entities appear once it is on.

The options:

| Option | Default | What it does |
|---|---|---|
| Publish the lock's activity | off | Turns the reading of the lock's records on |
| Record lines | on | Gives each record a logbook line; turn it off to compare the other two ways alone |

To turn off the Record entity or a sensor, disable it in its entity settings.

## First way: the Record entity

The event entity Record (`event.<lock>_record`) is triggered for each record. Its event type is named after the record's class, such as `code_operation` for a code operation, or is `unknown_record` for a record the decoder does not know. The record's data is in its attributes, under the entity's more-info dialog, Details.

## Second way: the record lines

Each record gets a logbook line at the lock's time of the record. A line whose time is not later than the previous line's is placed 1 ms after it, so the lines keep their order. A record with no time, such as an unknown record, gets 1 ms after the previous line.

- The name is the record's label, such as "Code operation", followed by " (<name>)" when a namer, such as Yale Access Bluetooth Keypad, named the record.
- The message is the record's decoded fields as `key: value`, joined by ", ". For a record with no decoded field, the message is `raw: ` followed by its bytes in hexadecimal.
- The icon is the one `yalexs_ble_activity` gives the same record.

The line is on the Activity page and on the integration's device page; a filter by the device or the Record entity shows one lock's lines. Each line is the bus event `yalexs_ble_activity_explore_record`, holding the record's data.

## Third way: the sensors

Each sensor is written from every record that has a value for it, and keeps its value across a restart.

| Sensor | Shows | Written from |
|---|---|---|
| Lock state | the lock state, as one of all 256 values of the byte | Lock operation, Code operation, Credential operation, Credential added, Credential deleted, Homekey operation, Dialog reboot |
| Door state | the door state, as one of all 256 values of the byte | Code operation, Credential operation, Credential added, Credential deleted, Door state changed, Dialog reboot |
| Battery voltage | the lock's battery voltage, in V | Lock operation, Code operation, Credential operation, Credential added, Credential deleted, Homekey operation |
| Battery | the lock's battery in % | Lock operation, Code operation, Credential operation, Credential added, Credential deleted, DPS info |
| Temperature | the lock's temperature, with no unit | Lock operation |
| Keypad battery | the keypad's battery, with no unit | Keypad info |
| Operating mode | Normal, Vacation, Privacy or Passage (August) | Lock operating mode |
| Jam state | jammed while locking or while unlocking (August) | Lock deadbolt jam |
| User | the latest name a namer gave a record | every record a namer names |

Battery voltage, Battery, Temperature and Keypad battery have history graphs and no logbook rows. With record lines on, a change of another sensor shows in the logbook as caused by the record's line.

The states of the enum sensors are the lock's, not those of Home Assistant's lock entity. Each value the decoder names shows as its word, such as Unlocked or Not initialized. A value with no name shows as written: `unknown_` followed by its value in lower-case hexadecimal, such as `unknown_08`. The values the decoder names unknown, lock state 0x00 and door state 0x00, are written as `unknown_00`, because Home Assistant uses "unknown" and "unavailable" for its own states.

## The record's data

The Record entity's attributes and the line's event hold:

- the record's decoded fields, under `yalexs-ble-activity-log`'s names, such as `current_lock_state` or `slot`;
- `backlog`: whether the record came from the lock's backlog;
- `log_type`: the record's type number;
- `timestamp`: the lock's time of the record, absent on a record with no decoded time;
- `serial`: the record's number, counting up from the entry's first record;
- `name`: the first name a namer gives the record, else null;
- `raw`: the record's 18 bytes in hexadecimal, on an `unknown_record` and on a record with no decoded field, such as Wi-Fi info.

Both also hold `event_type`. The line's event also holds `icon`, `device_id` and `entity_id`.

A named value is published in lower case, such as `unlocked`. A value with no name is `unknown_` followed by its value in lower-case hexadecimal, such as `unknown_08`. A `LockOperationCredType` value that is not one of its members, such as a combination of flags, is its number. The data has no `source`.

## Limits

- The integration registers for records once Home Assistant has started. `yalexs_ble_activity` registers first and takes the backlog of unread records, so while `yalexs_ble_activity` reads the lock, this integration gets only the records read after this integration registers.
- On the Activity page with no filter, a line does not say which lock wrote it.
- A record dated before the previous record shown, or more than 10 s ahead of Home Assistant's time, is not shown. On the entry's first read, neither is a record more than 24 hours older than the entry's setup.
