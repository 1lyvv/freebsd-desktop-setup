import os
import subprocess
from pathlib import Path


def run(command):
    print(f"\n$ {' '.join(command)}")
    subprocess.run(command, check=True)


# Find users in /home
home = Path("/home")
users = [p.name for p in home.iterdir() if p.is_dir()]

print("Users:")

for number, user in enumerate(users, start=1):
    print(f"{number}. {user}")

usernum = int(input("Enter the number of user: "))

if usernum < 1 or usernum > len(users):
    raise SystemExit("Invalid user number.")

username = users[usernum - 1]
user_home = home / username

print(f"\nSelected user: {username}")
print(f"Home: {user_home}")


# Update / upgrade
run(["pkg", "-y", "update"])
run(["pkg", "-y", "upgrade"])


# VirtualBox Guest Additions
run(["pkg", "install", "-y", "virtualbox-ose-additions"])

run(["sysrc", 'vboxguest_enable="YES"'])
run(["sysrc", 'vboxservice_enable="YES"'])


# Audio
run(["sysrc", 'snd_driver_load="YES"'])


# Add user to video group
run(["pw", "groupmod", "video", "-m", username])


# Xorg
run(["pkg", "install", "-y", "xorg"])


# Create .xinitrc
xinitrc = user_home / ".xinitrc"

xinitrc.write_text(
    """VBoxClient-all &
xterm -geometry 80x30+100+100 &
exec twm
"""
)

# Make sure the file belongs to the selected user
run(["chown", f"{username}:wheel", str(xinitrc)])


# xclip
run(["pkg", "install", "-y", "xclip"])


print("\nSetup finished!")
print("Run: startx")
print("To change the window manager, replace 'exec twm' with the window manager you want.")


