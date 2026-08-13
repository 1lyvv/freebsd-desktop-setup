# FreeBSD X11 Setup Script

A small Python script that automates the basic setup of an X11 desktop environment on FreeBSD.

## What it does

The script:

* Lets you choose a user from `/home`
* Updates and upgrades FreeBSD packages
* Installs Xorg
* Installs VirtualBox Guest Additions
* Enables the VirtualBox guest services
* Enables the audio driver
* Adds the selected user to the `video` group
* Installs `xclip`
* Creates a `.xinitrc` with:

  * `VBoxClient-all`
  * `xterm`
  * `twm`

After the setup, you can start X with:

```bash
startx
```

## Requirements

* FreeBSD
* Python 3
* Root privileges
* A user account in `/home`
* Internet connection
* VirtualBox (if you want the VirtualBox Guest Additions)

The script uses FreeBSD tools such as:

* `pkg`
* `sysrc`
* `pw`
* `chown`

## Usage

Run the script as root:

```bash
python3 main.py
```

Choose the user when prompted, then let the script complete the setup.

Afterwards, log in as the selected user and run:

```bash
startx
```

## Notes

This script is mainly intended for a **FreeBSD VM running in VirtualBox**.

The default window manager is `twm`. To use another window manager, install it and change:

```text
exec twm
```

in `.xinitrc`.

## Warning

The script modifies system configuration, installs packages, changes group membership, and creates the user's `.xinitrc`.

Review the script before running it on a real system.

## Credits

This project was inspired by the FreeBSD VirtualBox setup guide by **Notiee**:

[FreeBSD VirtualBox setup guide](https://gist.github.com/Notiee/b5a9cfd90ddceba1d89e1cb662fd4fce)

I automated some of the setup steps from the guide using Python.
