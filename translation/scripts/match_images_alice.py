"""
Extract English card images from Alice in Wonderland grid sheets and match
every Russian translated image in alice/c/ to its corresponding English card ID.

Every folder maps 1-to-1 to its exact English encounter set:
  al (34), bane (7), boon (7), inv (4 -> 5 EN incl. shared minicard),
  e_che (4), e_chs (6), e_crd (6), e_dis (4), e_gam (4), e_gur (4),
  e_jab (4), e_wal (4),
  s1 (21), s2a (21), s2b (40), s2c (27), s2d (30), s2e (25), s2f (26), s3 (30).
Total: 308 unique Russian clusters -> 309/309 unique English card IDs.

Outputs in AliceinWonderland_match/:
  sheets/            cached downloaded English grid sheets
  english/           cropped individual English card faces/backs
  cnum_cache.json    cached OCR of set numbers (N/TOTAL) & campaign numbers
  alice_matches.json matched records per unique English card ID
  alice_matches.txt  human-readable report incl. unmatched EN & unused RU files
  review_XX.jpg      side-by-side EN | RU visual review sheets (sorted by scope)
"""

import os
from translation_paths import REPO as REPO_PATH, PACK, ASSETS, TESSERACT, project, load_matches, save_matches
import re
import sys
import json
import tempfile
import subprocess
import concurrent.futures as cf
from collections import defaultdict, Counter

sys.stdout.reconfigure(encoding='utf-8')
import numpy as np
import requests
import imagehash
from PIL import Image, ImageOps, ImageDraw, ImageFont
from scipy.optimize import linear_sum_assignment

BASE = str(PACK)
REPO = str(REPO_PATH)
EN_ROOT = os.path.join(REPO, 'decomposed', 'campaign', 'Alice in Wonderland', 'AliceinWonderland.39916d')
EN_PARENT = os.path.dirname(EN_ROOT)
RU_ROOT = os.path.join(str(ASSETS), 'alice', 'c')
WORK_DIR = project('alice')
SHEET_DIR = os.path.join(WORK_DIR, 'sheets')
EN_IMG_DIR = os.path.join(WORK_DIR, 'english')
CNUM_CACHE = os.path.join(WORK_DIR, 'cnum_cache.json')

TESSERACT_EXE = TESSERACT

GENERIC_BACKS = (
    'F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB',
    'A2D42E7E5C43D045D72CE5CFC907E4F886C8C690',
)
RU_GENERIC_REFS = ('e_jab/001-card-b.webp', 'inv/004-card-b.webp')

ALICE_DECK_DIRS = {
    'FragmentsofAlice.c936eb', 'ShadowStrain.f4a4e9', 'MadTeaParty.6e7d25',
    'QueenofHearts.426724', 'TheJabberwock.a0c269', 'TheSnark.fc4aa4',
    'TheWhiteKing.dafb74', 'TheWhiteKnight.594775', 'TweedledumandTweedledee.823f3e',
    'WalrusandCarpenter.392b36', 'WhiteRabbit.43676b',
}

# Verified exact folder mapping for shared encounter sets (exact card names)
EXACT_SET_SCOPE = {
    # e_jab (4)
    'The Jabberwock': 'e_jab',
    'Claws That Catch': 'e_jab',
    'Eyes of Flame': 'e_jab',
    'Whiffling Through the Wood': 'e_jab',
    # e_wal (4)
    'The Walrus': 'e_wal',
    'The Carpenter': 'e_wal',
    'Of Cabbages and Kings': 'e_wal',
    'Whetted Appetite': 'e_wal',
    # e_che (4)
    'The Cheshire Cat': 'e_che',
    'Nonsensical Advice': 'e_che',
    'Petulant Creature': 'e_che',
    'Vanished Away': 'e_che',
    # e_chs (6)
    'Red Bishop': 'e_chs',
    'Red Knight': 'e_chs',
    'Red Pawn': 'e_chs',
    'Red Rook': 'e_chs',
    'Exchange Sacrifice': 'e_chs',
    'Threatened Position': 'e_chs',
    # e_crd (6)
    'Card Guard (Clubs)': 'e_crd',
    'Card Guard (Diamonds)': 'e_crd',
    'Card Guard (Hearts)': 'e_crd',
    'Card Guard (Spades)': 'e_crd',
    'Misdeal': 'e_crd',
    'Weak Hand': 'e_crd',
    # e_dis (4)
    'Cognitive Dissonance': 'e_dis',
    'Curiouser and Curiouser': 'e_dis',
    'Disjunction': 'e_dis',
    'Impossible Paths': 'e_dis',
    # e_gam (4)
    'Backward Logic': 'e_gam',
    'Brain Teaser': 'e_gam',
    'Questioning the Answer': 'e_gam',
    'Strange Challenge': 'e_gam',
    # e_gur (4)
    'Animated Shadow': 'e_gur',
    'Deepening Dusk': 'e_gur',
    'Edge of Your Vision': 'e_gur',
    'Haunting Shade': 'e_gur',
}

# Verified visually on review_00.jpg (boon/bane art was redrawn in Russian PnP)
BOON_BANE_ORDER = {
    'The Dodo': 1,
    'The Caterpillar': 2,
    'The Duchess': 3,
    'The Gryphon and the Mock Turtle': 4,
    'Humpty Dumpty': 5,
    'The Lion and the Unicorn': 6,
    'The White Queen': 7,
}

# Manual overrides verified visually from review sheets 00-19 (309/309 checked!)
MANUAL_OVERRIDES = {
    # id -> (folder, num, swapped)
    # --- inv (both minicards share inv/001) ---
    '5957de59-8718-4332-9066-ea2dfb69e750-m': ('inv', 1, False),
    '875b030c-3b40-4b14-8b3b-1d294acb6f8a-m': ('inv', 1, False),
    '875b030c-3b40-4b14-8b3b-1d294acb6f8a': ('inv', 2, False),
    '4ad4b6c2-31fd-4e21-8bc8-2785b13a280c': ('inv', 4, False),
    '7a567ba9-a40c-49b1-b02a-8029a0e74f0c': ('inv', 6, False),
    # --- al (Alice Liddell + Alice's Deck) ---
    '5957de59-8718-4332-9066-ea2dfb69e750': ('al', 1, False),   # Alice Liddell
    'd066840d-8a24-4a99-a128-1316c6a9eb04': ('al', 2, False),   # Alice's Courage
    '08fd87dc-a3f1-46ce-9c18-3030af5573bc': ('al', 4, False),   # Alice's Compassion
    'ffd75281-5ea1-4aa3-a7cd-c83ca0c5fd56': ('al', 6, False),   # Alice's Patience
    '1f5d54fe-639e-4ab8-9b5b-68d958f8ca5f': ('al', 8, False),   # Alice's Curiosity
    '5df56498-9f69-4283-b755-3b24c7e0f8d2': ('al', 10, False),  # Alice's Intuition
    '97d4927d-71eb-4fdb-9617-4d157dca455e': ('al', 12, False),  # Alice's Reason
    'fc2dc773-341c-4495-8e01-d88134c56398': ('al', 14, False),  # Lack of Courage
    '0839d1af-0c88-4800-9817-e082bc16693e': ('al', 16, False),  # Lack of Compassion
    '4c91b4ed-7506-4153-a4bd-c90aa96c7191': ('al', 18, False),  # Lack of Patience
    '1dcd2343-dc4e-4d57-9c18-06cc4f761528': ('al', 20, False),  # Lack of Curiosity
    '76f0f807-2df9-4fb1-b584-a134c8554852': ('al', 22, False),  # Lack of Intuition
    'd81a7b9b-d54a-48ef-8d3f-5996edb16260': ('al', 24, False),  # Lack of Reason
    '93631049-1413-42a9-a9de-eddffeeb73bf': ('al', 26, False),  # Still Ticking
    '1e17f9ad-2664-40b3-8042-7a6d206405f1': ('al', 27, False),  # Running Out of Time
    '640355b4-87e5-4372-a444-1e2abff95c21': ('al', 28, False),  # Talk of Many Things
    '955d1010-6753-4f3c-85dd-229824017f2a': ('al', 29, False),  # Shed a Bitter Tear
    '0a5e4308-a43c-4795-a9cd-59bf16f045f4': ('al', 30, False),  # The Best Butter
    'd49c7b3f-a1d4-4f4b-96ef-f688b86d83cd': ('al', 31, False),  # Wasn't Very Civil
    '51f34714-8c92-4afb-ad6e-b4e1c0cd4f60': ('al', 32, False),  # Empty Table
    '4a75bd81-7a0a-4fef-9c9d-e47172e5849c': ('al', 33, False),  # The Queen's Justice
    'cbf5ecbf-b8e2-4c9f-a111-b905a58731db': ('al', 34, False),  # Broke Her Crown
    '7c410043-29ee-47fa-bce7-06c2f74972e1': ('al', 35, False),  # Qualities of a Snark
    '331f07af-d4e0-42d9-8b8f-d311ae65887d': ('al', 36, False),  # Softly and Suddenly Vanished
    'ca1fe444-d104-4e67-86e8-6e48b408fd51': ('al', 37, False),  # Galumphing Back
    '8df5f588-7568-4cd4-a670-ef96a0351d24': ('al', 38, False),  # Jaws That Bite
    '0616567f-ced7-42ba-b56f-f10eeafe65fe': ('al', 39, False),  # Brothers in Arms
    'f97ab0d1-254e-4501-aa0d-36b007b9ca7a': ('al', 40, False),  # Sole Survivor
    'db8f888a-507d-4800-9c11-ca3a772e684d': ('al', 41, False),  # No Survivors
    '780502fe-962e-43da-93bb-56e9e90d68ab': ('al', 42, False),  # Royal Decree
    '8cd197bc-e23d-40dc-821e-d1b92d7eb741': ('al', 43, False),  # For Want of a Nail
    'f69ba460-7daf-4841-8750-f24dad04dc6c': ('al', 44, False),  # Glory and Honor
    '2c55f40c-ad40-4a7f-9d87-d7e0daf0e1cd': ('al', 45, False),  # The Better Part of Valor
    'b9cbace1-5c96-4d80-951d-9d34a910b2a6': ('al', 46, False),  # Shadow Strain
    # --- e_chs ---
    '7d6c4838-10c7-4df6-b5ba-2538404b1dbd': ('e_chs', 1, False),   # Red Pawn
    '70fab291-74af-43d5-9dd8-9757115e6672': ('e_chs', 5, False),   # Red Knight
    '68bcce0b-452e-4dc5-bec9-356dcdd374b3': ('e_chs', 7, False),   # Red Bishop
    '0f81fb69-a7ba-47dc-90f8-be759aafc006': ('e_chs', 8, False),   # Red Rook
    'a87ccfeb-8ee1-451e-8126-fe5a59dcac7a': ('e_chs', 9, False),   # Exchange Sacrifice
    '7290e8dd-65d3-42ca-a412-6616017a9615': ('e_chs', 11, False),  # Threatened Position
    # --- e_crd ---
    'bf2014a0-8822-4442-a9ea-17b2cff268e8': ('e_crd', 1, False),   # Card Guard (Clubs)
    '0d5aabbf-9225-47ff-a3cb-906de7be3bdc': ('e_crd', 3, False),   # Card Guard (Diamonds)
    '67f19ceb-f972-448d-a926-df995fa7a9be': ('e_crd', 5, False),   # Card Guard (Hearts)
    'f9e98716-8564-4876-8355-349adcafa485': ('e_crd', 7, False),   # Card Guard (Spades)
    '4e9be53a-f566-46b7-be0a-600f292e7a3e': ('e_crd', 9, False),   # Misdeal
    '1c78a54f-2b1f-43a7-b0c0-d7a43a1c578b': ('e_crd', 11, False),  # Weak Hand
    # --- e_dis ---
    '06cc5a50-8987-4052-bdee-2b2176773232': ('e_dis', 1, False),   # Cognitive Dissonance
    '903fb74f-ba36-4673-ae52-1a3a027a2088': ('e_dis', 3, False),   # Curiouser and Curiouser
    'd4c84145-b56a-43ba-8b58-81f0420be814': ('e_dis', 6, False),   # Disjunction
    '076c7253-4194-470c-b947-6d685e5ef486': ('e_dis', 9, False),   # Impossible Paths
    # --- e_gam ---
    '8dade2bd-06a2-4460-9e31-bf6a92b1ace4': ('e_gam', 1, False),   # Backward Logic
    '1f612948-3421-43a0-a106-5e43cc7c7fdf': ('e_gam', 4, False),   # Brain Teaser
    'c5420d39-4969-401c-99b3-ba1b2dda81e4': ('e_gam', 6, False),   # Questioning the Answer
    'af3bfe24-3f61-478e-9ae7-c66fa4e1c137': ('e_gam', 9, False),   # Strange Challenge
    # --- e_gur ---
    'f6985f45-dd8b-444a-87a8-c1d9e09e3758': ('e_gur', 1, False),   # Animated Shadow
    '4591a557-eb7f-44ad-a406-df71333e6228': ('e_gur', 3, False),   # Deepening Dusk
    '96a25646-70f4-4e9d-974c-d1f26bfb9522': ('e_gur', 6, False),   # Edge of Your Vision
    '1bcf6ec3-c7b4-4df5-9008-b40c70e18280': ('e_gur', 9, False),   # Haunting Shade
    # --- s1 ---
    'ed98a57c-6aeb-42e9-aa1d-852cb82d5cab': ('s1', 3, False),   # Act 1 - Sphinx's Riddle
    '66e4ff3a-bb17-4a69-9670-3f24ce2a43cd': ('s1', 4, False),   # Act 2 - House Sitting
    '5678c8cf-3f02-4aa0-8c2b-d12320f4cb30': ('s1', 5, False),   # Act 3 - Follow the White Rabbit
    'bf7324f5-1a56-47d2-80a0-668e21916bb7': ('s1', 6, False),   # Act 3 - Through the Looking-Glass
    '05e53e49-a070-4042-8480-0b24a4a65fd7': ('s1', 8, False),   # Independence Square (fix wrong swap!)
    '4798efd6-2b54-461c-86c4-ed02c0460ad7': ('s1', 14, False),  # The White Rabbit
    '086ec58d-3d49-4140-90a5-f520c00cbd7d': ('s1', 15, False),  # The Looking-Glass
    '08359fc1-6439-4955-9d21-5ee685e89504': ('s1', 27, False),  # Strange Refreshments
    'ee3a480a-7660-467e-92e8-060f91ea244b': ('s1', 28, False),  # Looking-Glass Book
    # --- s2a ---
    '39f229a3-a4e3-4e1f-999a-dcc633c5eb3d': ('s2a', 7, False),  # White Rabbit's House
    '321996ca-3a5d-40c5-94d5-e805e848cbd2': ('s2a', 8, False),  # Sandy Strand
    'b4e42ac9-9c25-4fb5-bfea-2529666d258c': ('s2a', 9, False),  # Tidal Pools
    '882cb63d-b571-4b25-9c59-920adfbd160c': ('s2a', 10, False), # Rocky Outcropping
    'b7bd5434-bfb2-4489-a7da-1f0c3c93fa6e': ('s2a', 11, False), # Sheltered Shallows
    '912436ed-9931-460f-a889-78e45ab608cc': ('s2a', 12, False), # Twining Reef
    'de8fee60-a724-40e4-9b1a-f39127ead2a7': ('s2a', 13, False), # Bill the Lizard
    '0e4902a2-f967-4e43-a2ec-e71b003a2c9c': ('s2a', 14, False), # The Eldest Oyster
    '974e3235-96a0-451e-8b80-92ad396725ce': ('s2a', 17, False), # Digging for Apples
    '5b89f89f-fe02-4308-a66d-2ab75feb9f54': ('s2a', 27, False), # Tidal Surge
    # --- s2b ---
    'b3d0fb8b-e31e-4c86-884a-7a11828e419e': ('s2b', 6, False),  # Agenda 2 - The Mad March Hare
    'acfa684e-ef6b-4441-b013-3c6a1060d147': ('s2b', 7, False),  # Agenda 2 - The Mad Hatter
    'd2e7f859-7724-409d-a0fe-bb8ad4caaf97': ('s2b', 12, False), # Center of the Table
    '2be1d7b0-8047-4050-8c29-dc6c900bb831': ('s2b', 13, False), # Head of the Table
    '3987ff57-e1c5-4b38-98fd-875a5b15a61e': ('s2b', 14, False), # Adirondack Chair
    'ebcfb3e7-6077-4a50-98c1-569bad8876d2': ('s2b', 15, False), # Armchair
    '7766f508-47ac-4c15-bf26-57d23c5ab3ec': ('s2b', 16, False), # Barstool
    '66f9073e-05e8-4cc3-be00-8443cf25bedb': ('s2b', 17, False), # Club Chair
    '1e766c2c-d31a-46c0-bf2b-f185bea7cba9': ('s2b', 18, False), # Deck Chair
    '2806147a-c06c-44b9-bb13-1f0bfc3eced7': ('s2b', 19, False), # Dining Chair
    '0c24ab00-9e69-40b8-b066-219b0962fefd': ('s2b', 20, False), # Folding Chair
    '4c1ae090-68f7-4de0-acc2-5a5e4da48c9d': ('s2b', 21, False), # Ornate Chair
    '440f3f99-5530-4b4e-9f8c-fd26cb158e5f': ('s2b', 22, False), # Patio Chair
    '0cbd021b-73af-4151-844b-0a8cbca36f66': ('s2b', 23, False), # Rocking Chair
    '6d02fc92-541d-4a56-a4a1-9b4643209817': ('s2b', 24, False), # Salon Chair
    '98ed0414-9341-4a39-afce-17d01d60bf0a': ('s2b', 25, False), # Scissor Chair
    '552dcb4e-be14-4941-b476-7dc9ae36c902': ('s2b', 26, False), # Swivel Chair
    '1f4e1f23-0bd6-41f8-a637-3b7fa46a8b8e': ('s2b', 27, False), # Throne
    'cdfc1463-0c37-4377-bb45-c70dc085789d': ('s2b', 28, False), # Wicker Chair
    'a6d255c1-1775-4528-9220-7919a7c72ed3': ('s2b', 29, False), # Wooden Stool
    '6fd44a38-7c17-4627-9e88-f696582b6e8b': ('s2b', 30, False), # The Dormouse
    '080aea1c-09a0-48f1-b550-2fa315d84368': ('s2b', 33, False), # Bizarre Brew
    '1be9aeb8-c908-49bb-afb6-1d2faffa4acb': ('s2b', 36, False), # Change Places!
    '6f657813-c1f3-4797-a7dd-01c9be742ff7': ('s2b', 40, False), # Clean Cup!
    'd490caff-3354-41d9-810b-305ddcdfd229': ('s2b', 42, False), # Mind Your Manners
    'df6ddda7-7389-401f-aa56-4aebb7363378': ('s2b', 52, False), # Two Days Wrong
    # --- s2c ---
    '4ff35eaf-4529-4af9-b004-f41e789eb771': ('s2c', 5, False),  # Act 1 - Lip Service
    '54678af4-a581-4afd-8d99-203b4a4e9a97': ('s2c', 6, False),  # Act 2 - Trail of Tart-crumbs
    'b2b4c248-ad3a-4bfc-b7b0-5db5b57be5c4': ('s2c', 7, False),  # Act 3 - Anger Management
    '94b008f6-82dc-451e-8473-c3f023fbd488': ('s2c', 8, False),  # Rose Garden
    '96af2d32-ce7a-4a83-89ef-1501ba73e2f6': ('s2c', 9, False),  # Croquet Grounds
    '6c4c3db1-ffdf-4d4c-a707-fdf32bbb705f': ('s2c', 10, False), # Hedge Maze
    'f65207c6-e585-4380-9957-f78829497804': ('s2c', 11, False), # Throne Room
    '10e54d5a-749f-439b-b9c8-b03af3a5bb0d': ('s2c', 12, False), # Dungeons
    '97220fb8-eb64-409b-b1c9-478079a77108': ('s2c', 13, False), # Courtroom
    '8e866a78-5569-445e-9c0c-e01f6c7b4233': ('s2c', 14, False), # Kitchens
    '36fca91a-73b1-4552-9a6c-0c06aee2134f': ('s2c', 15, False), # Guard Barracks
    'e266f34b-db64-454f-9f80-a8d63c5128ca': ('s2c', 20, False), # The Knave of Hearts
    'e8c51c41-8b53-4e63-8121-c72ea70b69f0': ('s2c', 21, False), # The King of Hearts
    # --- s2d ---
    'c653fe1a-ddcd-42de-91ff-0ce613f8a494': ('s2d', 10, False), # Field of Chasms
    '14992061-cbe7-482d-8b53-44d6bd1a0771': ('s2d', 11, False), # Mound of Crags
    'd1310944-6f74-4bdb-9dd0-bc5f35dd24ce': ('s2d', 17, False), # The Barrister's Trail
    '3648e817-835e-419d-8996-c37ea31802a6': ('s2d', 20, False), # The Bonnet-Maker's Trail
    'f57d7b5e-6384-49bf-84e5-5417a8a08fe4': ('s2d', 22, False), # The Bellman
    'f5467101-2e2d-40d5-9a04-ba46abd37ae6': ('s2d', 23, False), # Bandersnatch
    'db42a8be-4b21-4af0-b98a-c9f492f51b77': ('s2d', 25, False), # Borogrove
    '6b56c34d-0b10-401f-aff6-0dd598cf0e9f': ('s2d', 29, False), # Jubjub Bird
    '76001cb9-eff8-4268-9a10-306dbca65833': ('s2d', 38, False), # The Vorpal Blade
    # --- s2e ---
    'aafcc869-de23-427d-abdf-fd820656414f': ('s2e', 6, False),  # Overgrown Dell
    'e876d2c1-4729-4b21-a60a-b99def6afe81': ('s2e', 7, False),  # West Hill
    '3a0e5719-fce7-4310-b122-741910fc2578': ('s2e', 8, False),  # East Hill
    'edd4e60e-2130-41b7-a269-502f7f489467': ('s2e', 9, False),  # Northwest Slope (2/1)
    '2c764f5e-5236-4268-aae4-6c0875b4a69d': ('s2e', 10, False), # Northwest Slope (3/1)
    '712c8a22-e73d-483d-9ea9-b3f3c1d638da': ('s2e', 11, False), # Northeast Slope (2/1)
    'fefa4193-0504-4f38-b077-0bbb1e6f84da': ('s2e', 12, False), # Northeast Slope (3/1)
    '46a09064-9a67-437b-be26-6bebda1a08cd': ('s2e', 13, False), # Southwest Slope (5/1)
    '71d1b4fe-9fca-460a-9721-9193dbb67b9c': ('s2e', 14, False), # Southwest Slope (2/1)
    'ea2da5ac-00ca-4154-b558-70c0a080db40': ('s2e', 15, False), # Southeast Slope (5/1)
    '7ec7094c-15b8-4e3c-8a5d-966f18c5ca16': ('s2e', 16, False), # Southeast Slope (2/1)
    '23d866f9-42fe-4282-80af-ccd451559a57': ('s2e', 17, False), # Tweedledum
    '0dc8039a-986b-4328-91a0-6af131fc5ad1': ('s2e', 18, False), # Tweedledee
    '5f5cb673-3aad-4cd6-8b02-74a0efd2a06f': ('s2e', 20, False), # Caught in the Fray
    '3f100a1e-8509-4fab-9e1f-becac8f4a280': ('s2e', 26, False), # Dark Interference
    'e4ed86d6-6645-4a6c-b1e4-b5ea34498fc7': ('s2e', 28, False), # Gaining Ground
    '57002c35-ad62-43f4-8e46-84264ab36549': ('s2e', 33, False), # Tweedles' Rattle
    # --- s2f ---
    '4862c17b-1351-44cf-907b-0bb066d5e571': ('s2f', 2, False),  # Agenda 1 - Opening Strategy
    'cb8045ea-ef9a-491e-930c-39a20f25b563': ('s2f', 3, False),  # Agenda 2 - Countergambit
    '7a8b42b9-6fe5-4ee9-8109-d120045a037d': ('s2f', 4, False),  # Agenda 3 - File Occupation
    'cd98f665-f478-4f3d-bd89-f8ea4a6f9dc5': ('s2f', 8, False),  # Second Row
    'c2a1a141-f586-448d-aa9f-16cc7ea256dd': ('s2f', 9, False),  # Third Row
    'd9a29cfa-ce3b-45b2-82e9-a5afbf671ae7': ('s2f', 10, False), # Fourth Row
    '7483dfb5-2825-4455-844b-26f93b53e08c': ('s2f', 13, False), # Seventh Row
    '0a993c99-4d9b-40a8-a66f-f9dc61caecc0': ('s2f', 16, False), # The White King
    '980b75fe-14d9-440f-85be-fe5cad75c9a2': ('s2f', 19, False), # The Red Queen
    'c571b942-c83d-47d7-8c98-e203fddf6814': ('s2f', 20, False), # Discovered Attack
    '9a53c7ab-fdea-4223-be3e-98b07a4b46f5': ('s2f', 23, False), # King's Shadow
    'f9592a31-8718-4c08-918c-027756563c23': ('s2f', 25, False), # Overextended
    '13ff7cd4-730b-41ac-a2cd-3d2e719c4af2': ('s2f', 31, False), # Zugzwang
    '975302b4-6cee-4133-b44d-ee121308c816': ('s2f', 34, False), # The White Knight
    '1fb40d32-e3f5-4927-b3a6-989066ffa2e3': ('s2f', 35, False), # Absent Minded
    # --- s3 ---
    '4a76d7af-e801-454e-9c3a-306c3829d4d3': ('s3', 3, False),   # Agenda 2 - Mass Consumption
    '9ca59d63-5dea-4407-8ca9-1a2c1a6f3662': ('s3', 4, False),   # Agenda 3 - Last Light
    '65d65b98-d359-4c27-9e92-4f13a32a5faf': ('s3', 5, False),   # Act 1 - Separating Fantasy
    '091e4048-2818-4190-b201-1302de596da5': ('s3', 6, False),   # Act 2 - Darkest Before Dawn
    '870a3889-d582-4d14-96e7-74ae3e093d68': ('s3', 8, False),   # Rivertown
    '6781aa59-aa49-4779-848e-fa60eca4055e': ('s3', 10, False),  # French Hill
    '5c80e389-5ae3-421f-a9ff-e347ae95883d': ('s3', 11, False),  # Uptown
    '25f0685b-f9ab-4b17-a6fb-1efcf5ff8aeb': ('s3', 12, False),  # Southside
    'b13fad6e-bed9-4821-ab52-c8bfd818ad2d': ('s3', 15, False),  # Northside
    'b1f99cc8-0ecf-475e-946d-5a8308596478': ('s3', 16, False),  # Vacuous Void
    '03ef1336-4992-45a2-badf-92dab64e2980': ('s3', 22, False),  # Insatiable Shade
    '8dbcbeb1-3c3e-4e06-9098-788b398f410c': ('s3', 28, False),  # Living Eclipse
    '7c7813a1-ab70-44e4-9e7a-d6d5d25833cd': ('s3', 36, False),  # Shattering Psyche
    '8fb6bb97-9ba4-4fba-a4cf-39a753788ddd': ('s3', 42, False),  # Weakening Boundary
}

SWAP_MARGIN = 6


def is_generic_url(url):
    return any(g in url for g in GENERIC_BACKS)


def safe_filename(s):
    return re.sub(r'[^a-zA-Z0-9._-]', '_', s)


# ---------------------------------------------------------------------------
# English cards & extraction
# ---------------------------------------------------------------------------

def load_english_cards():
    by_id = defaultdict(list)
    total_files = 0
    for root, _, files in sorted(os.walk(EN_ROOT)):
        for f in sorted(files):
            if not f.endswith('.json'):
                continue
            p = os.path.join(root, f)
            d = json.load(open(p, encoding='utf-8'))
            if any(k in d for k in ('ContainedObjects', 'ContainedObjects_path', 'ContainedObjects_order')):
                continue
            if d.get('Name') not in ('Card', 'CardCustom') or not d.get('CustomDeck'):
                continue
            total_files += 1
            gm_str = d.get('GMNotes', '')
            if not gm_str and d.get('GMNotes_path'):
                gm_str = open(os.path.join(EN_PARENT, d['GMNotes_path']), encoding='utf-8').read()
            gm = json.loads(gm_str) if gm_str.strip() else {}
            cid = gm.get('id') or gm.get('TtsZoopGuid')
            if not cid:
                raise RuntimeError(f'No ID found for {p}')
            deck_key, deck = next(iter(d['CustomDeck'].items()))
            rel = os.path.relpath(p, EN_ROOT).replace('\\', '/')
            by_id[cid].append({
                'file': rel,
                'basename': f,
                'guid': d['GUID'],
                'name': d['Name'],
                'nick': d.get('Nickname', ''),
                'type': gm.get('type'),
                'id': cid,
                'card_id': d['CardID'],
                'deck_key': deck_key,
                'num_w': deck.get('NumWidth', 1),
                'num_h': deck.get('NumHeight', 1),
                'unique_back': deck.get('UniqueBack', False),
                'face_url': deck['FaceURL'],
                'back_url': deck['BackURL'],
                'sideways': d.get('SidewaysCard', False),
                'top': rel.split('/')[0],
            })

    print(f'English: {total_files} card files, {len(by_id)} unique IDs')
    uniq = []
    for cid, copies in sorted(by_id.items()):
        copies.sort(key=lambda c: (c['basename'], c['file']))
        c0 = copies[0]
        paths = [c['file'] for c in copies]
        uniq.append({**c0, 'files': paths, 'copy_count': len(copies)})
    return uniq


def sheet_local_path(url):
    tail = url.rstrip('/').split('/')[-1]
    name = tail if '.' in tail else tail[:20] + '.img'
    return os.path.join(SHEET_DIR, safe_filename(name))


def extract_english_images(uniq):
    os.makedirs(EN_IMG_DIR, exist_ok=True)
    sheet_cache = {}

    def get_sheet(url):
        if url not in sheet_cache:
            sheet_cache[url] = Image.open(sheet_local_path(url)).convert('RGB')
        return sheet_cache[url]

    for u in uniq:
        cid_safe = safe_filename(u['id'])
        u['en_face'] = os.path.join(EN_IMG_DIR, f'{cid_safe}_face.jpg')
        u['en_back'] = None if is_generic_url(u['back_url']) else os.path.join(EN_IMG_DIR, f'{cid_safe}_back.jpg')
        assert os.path.exists(u['en_face']), f'Missing extracted English face: {u["en_face"]}'
        if u['en_back']:
            assert os.path.exists(u['en_back']), f'Missing extracted English back: {u["en_back"]}'


def scope_of(u):
    paths = u['files']
    if u['id'] in MANUAL_OVERRIDES:
        return MANUAL_OVERRIDES[u['id']][0]
    if any('WonderlandBoons' in p for p in paths):
        return 'boon'
    if any('WonderlandBanes' in p for p in paths):
        return 'bane'
    if u['nick'] in EXACT_SET_SCOPE:
        return EXACT_SET_SCOPE[u['nick']]
    if any(p.startswith('EpilogueSPOILERALERT') for p in paths):
        return 'inv'
    top = u['top']
    if top.startswith('1ArkhaminWonderland'):
        return 's1'
    if top.startswith('2-AASeaofTroubles'):
        return 's2a'
    if top.startswith('2-BTempestinaTeapot'):
        return 's2b'
    if top.startswith('2-CBleedingHearts'):
        return 's2c'
    if top.startswith('2-DWildSnarkChase'):
        return 's2d'
    if top.startswith('2-ESiblingRivalry'):
        return 's2e'
    if top.startswith('2-FFoolsMate'):
        return 's2f'
    if top.startswith('3LucidNightmare'):
        if any(any(part in ALICE_DECK_DIRS for part in p.split('/')) for p in paths):
            return 'al'
        return 's3'
    raise RuntimeError(f'Unknown scope for {u["nick"]} ({u["id"]}): {paths}')


# ---------------------------------------------------------------------------
# Hashing & strict copy check
# ---------------------------------------------------------------------------

_hcache = {}
_gcache = {}


def hashes(path, rot=0):
    key = (path, rot)
    if key not in _hcache:
        with Image.open(path) as im:
            im = im.convert('RGB')
            if rot:
                im = im.rotate(rot, expand=True)
            im = im.resize((300, 420) if im.size[1] > im.size[0] else (420, 300))
            _hcache[key] = (
                imagehash.phash(im),
                imagehash.dhash(im),
                imagehash.colorhash(im, binbits=3),
            )
    return _hcache[key]


def art_hashes(path, rot=0):
    """Hash cropped art/center region (reduces card-frame style mismatch)."""
    key = ('art', path, rot)
    if key not in _hcache:
        with Image.open(path) as im:
            im = im.convert('RGB')
            if rot:
                im = im.rotate(rot, expand=True)
            w, h = im.size
            if w > h:
                box = (int(w * 0.05), int(h * 0.14), int(w * 0.56), int(h * 0.88))
            else:
                box = (int(w * 0.12), int(h * 0.14), int(w * 0.88), int(h * 0.55))
            c = im.crop(box).resize((240, 240))
            _hcache[key] = (
                imagehash.phash(c),
                imagehash.dhash(c),
                imagehash.colorhash(c, binbits=3),
            )
    return _hcache[key]


def is_landscape(path):
    with Image.open(path) as im:
        return im.size[0] > im.size[1]


def hdist(p1, p2):
    rots = [0] if is_landscape(p1) == is_landscape(p2) else [90, 270]
    h1 = hashes(p1, 0)
    a1 = art_hashes(p1, 0)
    best = None
    for r in rots:
        h2 = hashes(p2, r)
        a2 = art_hashes(p2, r)
        df = (h1[0] - h2[0]) + (h1[1] - h2[1]) + 0.5 * (h1[2] - h2[2])
        da = (a1[0] - a2[0]) + (a1[1] - a2[1]) + 0.5 * (a1[2] - a2[2])
        d = 0.6 * df + 0.4 * da
        if best is None or d < best[0]:
            best = (float(d), r)
    return best


def thumb_gray(path):
    if path not in _gcache:
        with Image.open(path) as im:
            im = im.convert('L')
            im = im.resize((150, 210) if im.size[1] > im.size[0] else (210, 150))
            _gcache[path] = np.asarray(im, dtype=np.float32)
    return _gcache[path]


def same_card_copy(p, q, max_mad=0.5):
    if is_landscape(p) != is_landscape(q):
        return False
    ap, aq = thumb_gray(p), thumb_gray(q)
    return float(np.abs(ap - aq).mean()) <= max_mad


# ---------------------------------------------------------------------------
# Collector number OCR (campaign number + set N/TOTAL)
# ---------------------------------------------------------------------------

SET_NUM_RE = re.compile(r'(\d{1,2})\s*[/|]\s*(\d{1,2})\b')
CAMP_NUM_RE = re.compile(r'(\d{1,3})\s*$')


def ocr_footer_info(path):
    """Return {'set_n': int|None, 'set_tot': int|None, 'camp': int|None}."""
    with Image.open(path) as raw:
        im = raw.convert('L')
    # Handle landscape cards stored portrait? No, test rotated too if landscape
    w, h = im.size
    if w > h:
        box = (int(w * 0.55), int(h * 0.90), w, h)
    else:
        box = (int(w * 0.52), int(h * 0.925), w, h)
    c = im.crop(box).resize((int((box[2] - box[0]) * 3), int((box[3] - box[1]) * 3)), Image.BICUBIC)
    tmp_dir = tempfile.gettempdir()
    pid_tid = f'{os.getpid()}_{hash(path) & 0xffffffff}'
    res_dict = {'set_n': None, 'set_tot': None, 'camp': None}
    for inv in (True, False):
        proc = ImageOps.invert(c) if inv else c
        tp = os.path.join(tmp_dir, f'cn_{pid_tid}.png')
        proc.save(tp)
        try:
            txt = subprocess.run(
                [TESSERACT_EXE, tp, 'stdout', '--psm', '7', '-c', 'tessedit_char_whitelist=0123456789/ -'],
                capture_output=True, text=True, timeout=15
            ).stdout.strip()
        except Exception:
            txt = ''
        finally:
            if os.path.exists(tp):
                try:
                    os.remove(tp)
                except OSError:
                    pass
        if res_dict['set_n'] is None:
            m = SET_NUM_RE.search(txt)
            if m:
                n, tot = int(m.group(1)), int(m.group(2))
                if 0 < n <= tot <= 99:
                    res_dict['set_n'] = n
                    res_dict['set_tot'] = tot
        if res_dict['camp'] is None:
            tail = txt.split('/')[-1] if '/' in txt else txt
            nums = [int(x) for x in re.findall(r'\d+', tail)]
            if nums:
                cand = nums[-1]
                if 1 <= cand <= 320 and cand != res_dict['set_tot']:
                    res_dict['camp'] = cand
    return res_dict


def ocr_all(paths):
    cache = json.load(open(CNUM_CACHE, encoding='utf-8')) if os.path.exists(CNUM_CACHE) else {}
    todo = [p for p in sorted(set(paths)) if p and p not in cache]
    if todo:
        print(f'Running footer OCR on {len(todo)} images (cached: {len(cache)})...')
        done = 0
        with cf.ThreadPoolExecutor(8) as ex:
            for p, r in zip(todo, ex.map(ocr_footer_info, todo)):
                cache[p] = r
                done += 1
                if done % 150 == 0 or done == len(todo):
                    print(f'  OCR {done}/{len(todo)}')
        json.dump(cache, open(CNUM_CACHE, 'w', encoding='utf-8'), ensure_ascii=False)
    else:
        print(f'Footer OCR cached ({len(cache)} entries)')
    return cache


# ---------------------------------------------------------------------------
# Russian catalog & exact copy clustering (MAD <= 0.5)
# ---------------------------------------------------------------------------

def load_russian():
    generic_refs = [os.path.join(RU_ROOT, *r.split('/')) for r in RU_GENERIC_REFS]
    ref_hashes = [hashes(g) for g in generic_refs]

    def is_ru_generic(p):
        hp = hashes(p)
        return any((hp[0] - hg[0]) + (hp[1] - hg[1]) <= 8 for hg in ref_hashes)

    folders = {}
    all_files = []
    ru_generic = set()
    for d in sorted(os.listdir(RU_ROOT)):
        dp = os.path.join(RU_ROOT, d)
        if not os.path.isdir(dp):
            continue
        pairs = {}
        for f in sorted(os.listdir(dp)):
            m = re.match(r'^(\d+)-card-([ab])\.webp$', f)
            if not m:
                raise RuntimeError(f'Unexpected filename: {d}/{f}')
            num, side = int(m.group(1)), m.group(2)
            fp = os.path.join(dp, f)
            pairs.setdefault(num, {})[side] = fp
            all_files.append(fp)
            if side == 'b' and is_ru_generic(fp):
                ru_generic.add(fp)
        folders[d] = pairs

    clusters = {}
    for d, pairs in sorted(folders.items()):
        cs = []
        for num in sorted(pairs):
            pa = pairs[num]['a']
            pb = pairs[num].get('b')
            pb_gen = (pb in ru_generic) if pb else True
            placed = False
            for c in cs:
                if c['b_generic'] != pb_gen:
                    continue
                if not same_card_copy(c['a'], pa):
                    continue
                if not pb_gen and c['b'] and pb and not same_card_copy(c['b'], pb):
                    continue
                c['nums'].append(num)
                c['all_files'].extend(p for p in (pa, pb) if p)
                placed = True
                break
            if not placed:
                cs.append({
                    'folder': d,
                    'num': num,
                    'nums': [num],
                    'a': pa,
                    'b': None if pb_gen else pb,
                    'raw_b': pb,
                    'b_generic': pb_gen,
                    'all_files': [p for p in (pa, pb) if p],
                })
        clusters[d] = cs
    print(f'Russian: {len(all_files)} files -> {sum(len(cs) for cs in clusters.values())} clusters ({len(ru_generic)} generic backs)')
    return clusters, all_files, ru_generic


# ---------------------------------------------------------------------------
# Matching & review sheets
# ---------------------------------------------------------------------------

def pair_cost_and_meta(u, c, ocr):
    ef, eb = u['en_face'], u['en_back']
    ra, rb = c['a'], c['b']

    d_fa, r_fa = hdist(ef, ra)
    if eb and rb:
        d_bb, r_bb = hdist(eb, rb)
        d_fb, r_fb = hdist(ef, rb)
        d_ba, r_ba = hdist(eb, ra)
        straight_d = d_fa + d_bb
        swap_d = d_fb + d_ba
        if swap_d + SWAP_MARGIN < straight_d:
            cost = swap_d
            rf, rb_out, rot_f, rot_b, swapped = rb, ra, r_fb, r_ba, True
            df, db = d_fb, d_ba
        else:
            cost = straight_d
            rf, rb_out, rot_f, rot_b, swapped = ra, rb, r_fa, r_bb, False
            df, db = d_fa, d_bb
    elif eb and not rb:
        cost = d_fa + 200.0
        rf, rb_out, rot_f, rot_b, swapped = ra, None, r_fa, 0, False
        df, db = d_fa, 200.0
    elif not eb and rb:
        d_fb, r_fb = hdist(ef, rb)
        if d_fb + SWAP_MARGIN < d_fa:
            cost = d_fb + 10.0
            rf, rb_out, rot_f, rot_b, swapped = rb, None, r_fb, 0, True
            df, db = d_fb, 0.0
        else:
            cost = d_fa + 10.0
            rf, rb_out, rot_f, rot_b, swapped = ra, None, r_fa, 0, False
            df, db = d_fa, 0.0
    else:
        cost = d_fa
        rf, rb_out, rot_f, rot_b, swapped = ra, None, r_fa, 0, False
        df, db = d_fa, 0.0

    # Collector number OCR boost (very strong for disambiguating same-art variants!)
    oe = ocr.get(ef) or {}
    or_ = ocr.get(ra) or {}
    if oe.get('camp') is not None and or_.get('camp') is not None:
        if oe['camp'] == or_['camp']:
            cost -= 40.0
        else:
            cost += 15.0
    if oe.get('set_n') is not None and or_.get('set_n') is not None:
        if oe['set_n'] == or_['set_n']:
            cost -= 15.0
        else:
            cost += 5.0

    return cost, {
        'ru_face': rf,
        'ru_back': rb_out,
        'swapped': swapped,
        'rot_face': rot_f,
        'rot_back': rot_b,
        'dist_face': round(df, 1),
        'dist_back': round(db, 1) if eb else None,
        'cost': round(cost, 1),
        'ocr_en': oe,
        'ocr_ru': or_,
    }


def make_review_sheets(out, per_sheet=24):
    try:
        font = ImageFont.truetype('arial.ttf', 12)
    except OSError:
        font = None
    pairs = []
    for o in sorted(out, key=lambda o: (o['folder'], o['base'], o['nick'])):
        flag = ''
        if (o['dist_face'] or 0) > 25:
            flag += ' !F'
        if (o['dist_back'] or 0) > 25:
            flag += ' !B'
        if o['swapped']:
            flag += ' SW'
        lab = f"{o['folder']}/{o['base']:03d} {o['nick'][:24]}{flag}"
        pairs.append((o['en_face'], o['ru_face'], o['rot_face'], lab, o['dist_face']))
        if o['en_back']:
            pairs.append((o['en_back'], o['ru_back'], o['rot_back'], f"  back d={o['dist_back']}", o['dist_back']))
    W, H, cols = 220, 290, 4
    for f in os.listdir(WORK_DIR):
        if f.startswith('review_') and f.endswith('.jpg'):
            os.remove(os.path.join(WORK_DIR, f))
    cnt = 0
    for s in range(0, len(pairs), per_sheet):
        chunk = pairs[s:s + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        S = Image.new('RGB', (cols * (2 * W + 16), rows * (H + 22)), 'white')
        dr = ImageDraw.Draw(S)
        for i, (e, r, rot, lab, dist) in enumerate(chunk):
            x, y = (i % cols) * (2 * W + 16), (i // cols) * (H + 22)
            for j, (p, rr) in enumerate(((e, 0), (r, rot))):
                if not p:
                    dr.text((x + j * W + 10, y + 100), 'NONE', fill='red', font=font)
                    continue
                with Image.open(p) as im:
                    im = im.convert('RGB')
                    if rr:
                        im = im.rotate(rr, expand=True)
                    im.thumbnail((W - 4, H - 4))
                    S.paste(im, (x + j * W + 2, y + 2))
            dr.text((x + 2, y + H + 2), lab, fill=('red' if (dist or 0) > 25 else 'black'), font=font)
        S.save(os.path.join(WORK_DIR, f'review_{cnt:02d}.jpg'), quality=82)
        cnt += 1
    print(f'Wrote {cnt} review sheets')


def main():
    os.makedirs(WORK_DIR, exist_ok=True)
    uniq = load_english_cards()
    extract_english_images(uniq)
    clusters_by_folder, all_ru_files, ru_generic = load_russian()

    en_by_scope = defaultdict(list)
    for u in uniq:
        sc = scope_of(u)
        u['scope'] = sc
        en_by_scope[sc].append(u)

    print('\n=== EXACT 1-TO-1 SCOPE CHECK ===')
    for sc in sorted(set(clusters_by_folder) | set(en_by_scope)):
        en_n = len(en_by_scope[sc])
        ru_n = len(clusters_by_folder[sc])
        ok = 'OK' if (en_n == ru_n or (sc == 'inv' and en_n == 5 and ru_n == 4)) else 'MISMATCH!'
        print(f'  {sc:6s}: EN={en_n:2d}, RU={ru_n:2d}  [{ok}]')

    ocr_paths = [u['en_face'] for u in uniq] + [c['a'] for cs in clusters_by_folder.values() for c in cs]
    ocr = ocr_all(ocr_paths)

    matched = []
    used_clusters = set()

    for sc in sorted(en_by_scope):
        en_list = sorted(en_by_scope[sc], key=lambda u: (u['nick'], u['id']))
        ru_list = clusters_by_folder[sc]
        ru_by_num = {c['num']: c for c in ru_list}

        # Apply explicit manual overrides & verified boon/bane order first
        rem_en = []
        taken_ru = set()
        for u in en_list:
            ov = MANUAL_OVERRIDES.get(u['id'])
            if ov:
                fld, num, force_swap = ov
                c = ru_by_num[num]
                taken_ru.add(num)
                used_clusters.add((fld, num))
                rf = c['b'] if force_swap else c['a']
                rb_out = (c['a'] if force_swap else c['b']) if u['en_back'] else None
                df, rot_f = hdist(u['en_face'], rf)
                if u['en_back'] and rb_out:
                    db, rot_b = hdist(u['en_back'], rb_out)
                else:
                    db, rot_b = None, 0
                meta = {
                    'ru_face': rf,
                    'ru_back': rb_out,
                    'swapped': force_swap,
                    'rot_face': rot_f,
                    'rot_back': rot_b,
                    'dist_face': round(df, 1),
                    'dist_back': round(db, 1) if db is not None else None,
                    'cost': round(df + (db or 0.0), 1),
                    'ocr_en': ocr.get(u['en_face']) or {},
                    'ocr_ru': ocr.get(c['a']) or {},
                }
                matched.append(_build_rec(u, c, meta, 'manual'))
            elif sc in ('boon', 'bane') and u['nick'] in BOON_BANE_ORDER:
                num = BOON_BANE_ORDER[u['nick']]
                c = ru_by_num[num]
                taken_ru.add(num)
                used_clusters.add((sc, num))
                _, meta = pair_cost_and_meta(u, c, ocr)
                matched.append(_build_rec(u, c, meta, 'order-verified'))
            else:
                rem_en.append(u)

        rem_ru = [c for c in ru_list if c['num'] not in taken_ru]
        if rem_en:
            assert len(rem_en) == len(rem_ru), f'Scope {sc}: rem_en={len(rem_en)} vs rem_ru={len(rem_ru)}'
            cost_mat = np.zeros((len(rem_en), len(rem_ru)), dtype=np.float64)
            meta_cache = {}
            for i, u in enumerate(rem_en):
                for j, c in enumerate(rem_ru):
                    cost, meta = pair_cost_and_meta(u, c, ocr)
                    cost_mat[i, j] = cost
                    meta_cache[(i, j)] = meta
            ri, ci = linear_sum_assignment(cost_mat)
            for i, j in zip(ri, ci):
                u, c = rem_en[i], rem_ru[j]
                used_clusters.add((c['folder'], c['num']))
                matched.append(_build_rec(u, c, meta_cache[(i, j)], 'lsa'))

    unused_clusters = [c for d, cs in sorted(clusters_by_folder.items()) for c in cs if (d, c['num']) not in used_clusters]
    accounted_ru = set(ru_generic)
    for m in matched:
        accounted_ru.update(m['ru_all_files'])
    unaccounted_ru = sorted(set(all_ru_files) - accounted_ru)

    rots_by_path = defaultdict(set)
    for m in matched:
        if m['ru_face']:
            rots_by_path[m['ru_face']].add(m['rot_face'])
        if m['ru_back']:
            rots_by_path[m['ru_back']].add(m['rot_back'])
    rot_conflicts = {p: rs for p, rs in rots_by_path.items() if len(rs) > 1}

    rel = lambda p: os.path.relpath(p, RU_ROOT).replace('\\', '/') if p else '-'
    with open(os.path.join(WORK_DIR, 'alice_matches.txt'), 'w', encoding='utf-8') as f:
        for m in sorted(matched, key=lambda m: (m['folder'], m['base'], m['nick'])):
            f.write(
                f"{m['folder']}/{m['base']:03d} [{m['how']:6s}] (copies={m['nums']}) <- {m['nick']} ({m['id']})\n"
                f"    face: {rel(m['ru_face'])} rot={m['rot_face']} d={m['dist_face']}"
                f"{' SWAPPED' if m['swapped'] else ''}\n"
                f"    back: {rel(m['ru_back']) if m['en_back'] else '(generic kept)'} rot={m['rot_back']} d={m['dist_back']}\n"
                f"    ocr: EN={m['ocr_en']} RU={m['ocr_ru']}\n"
            )
        f.write(f'\nUNUSED RU CLUSTERS: {len(unused_clusters)}\n')
        for c in unused_clusters:
            f.write(f"  {c['folder']}/{c['num']:03d}\n")
        f.write(f'\nUNACCOUNTED RU FILES: {len(unaccounted_ru)}\n')
        for p in unaccounted_ru:
            f.write(f"  {rel(p)}\n")
        f.write(f'\nROTATION CONFLICTS: {len(rot_conflicts)}\n')
        for p, rs in rot_conflicts.items():
            f.write(f"  {rel(p)}: {rs}\n")

    save_matches(os.path.join(WORK_DIR, 'alice_matches.json'), matched)

    print(f'\n=== FINAL SUMMARY ===')
    print(f'Matched EN: {len(matched)}/{len(uniq)}')
    print(f'Unused RU clusters: {len(unused_clusters)}')
    print(f'Unaccounted RU files: {len(unaccounted_ru)}')
    print(f'Swapped sides: {sum(m["swapped"] for m in matched)}')
    print(f'Rotated images: {sum(1 for p, rs in rots_by_path.items() if rs - {0})}')
    print(f'Rotation conflicts: {len(rot_conflicts)}')
    make_review_sheets(matched)


def _build_rec(u, c, meta, how):
    return {
        'id': u['id'],
        'guid': u['guid'],
        'name': u['name'],
        'nick': u['nick'],
        'type': u['type'],
        'scope': u['scope'],
        'how': how,
        'files': u['files'],
        'basename': u['basename'],
        'face_url': u['face_url'],
        'back_url': u['back_url'],
        'en_face': u['en_face'],
        'en_back': u['en_back'],
        'sideways': u['sideways'],
        'folder': c['folder'],
        'base': c['num'],
        'nums': c['nums'],
        'ru_all_files': c['all_files'],
        **meta,
    }


if __name__ == '__main__':
    main()
