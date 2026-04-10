import csv
import time
from telethon.sync import TelegramClient
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.types import InputPeerUser
from telethon.errors import FloodWaitError

# Replace with your Telegram API credentials
api_id = '25448480'
api_hash = '75553a1259d7256f5fa04870f07a780b'
phone_number = '+918839637720'
channel_username = '@fresherJobs2025'  # e.g., '@yourchannel'

# Initialize the Telegram client
client = TelegramClient('session', api_id, api_hash)

async def add_members_to_channel():
    await client.start(phone_number)
    print("Logged in successfully!")

    # Open the CSV file
    with open('members.csv', 'r') as file:
        reader = csv.DictReader(file)
        
        # Read members from the file
        for row in reader:
            try:
                user_id = int(row['id'])
                access_hash = int(row['access_hash'])
                user = InputPeerUser(user_id, access_hash)

                # Add the user to the channel
                await client(InviteToChannelRequest(channel_username, [user]))
                print(f"Added user {user_id} successfully!")
            
            except FloodWaitError as e:
                wait_time = e.seconds
                print(f"Flood wait error encountered. Waiting for {wait_time} seconds...")
                time.sleep(wait_time)
                # Retry the same user after waiting
                continue

            except Exception as e:
                print(f"Failed to add user {row['id']}: {e}")

    await client.disconnect()

# Run the function
with client:
    client.loop.run_until_complete(add_members_to_channel())