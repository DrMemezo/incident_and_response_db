
# HELPER FILE FOR THE TEMPORATY VERSION HANDELING AND ACCEPTING

import os
import json
import shutil
from src.utils import ROOT_DIR

TEMP_DIR = os.path.join(ROOT_DIR, "data", "temp")
APPROVED_DIR = os.path.join(ROOT_DIR, "data", "case_files")


# finds the next minor version number 
def get_next_minor(case_id, major_ver):
    case_folder = os.path.join(TEMP_DIR, f"case_{case_id}")
    if not os.path.exists(case_folder): #does the minor path exist?
        return 1 # if nto then the highest minor ver is 1

    prefix = f"v{major_ver}."
    highest = 0 # max finding algo
    for folder in os.listdir(case_folder): #list of strings that has the names of folders
        if folder.startswith(prefix):
            num = int(folder.split(".")[1]) # split the major and minor part into a array of strings, convert second to int
            if num > highest: 
                highest = num

    #once checked every folder, return the highest minor version + 1
    return highest + 1


# the actual saving part of the temp version
def save_temp_version(case_id, major_ver, staff_id, codename, time_of_incident, filepaths=None, summary=""):
    if filepaths is None:
        filepaths = []

    # make sure all files exist before creating any folders
    for filepath in filepaths:
        if not os.path.exists(filepath):
            print(f"Error! File not found: {filepath}")
            return None

    minor_ver = get_next_minor(case_id, major_ver)
    version_folder = os.path.join(TEMP_DIR, f"case_{case_id}", f"v{major_ver}.{minor_ver}")
    os.makedirs(version_folder, exist_ok=True) # make the temp folder for this minor ver

    # keep track of the files that were copied
    saved_files = []
    for filepath in filepaths:
        filename = os.path.basename(filepath) #get the name of he file
        shutil.copy2(filepath, os.path.join(version_folder, filename)) #copy it to temp directory
        saved_files.append(filename) # add to saved files lsit

    # save the proposed changes in a small json file inside the same folder that will show the approver who and what the changes requested are
    draft = {
        "case_id": case_id,
        "major": major_ver,
        "minor": minor_ver,
        "version": f"{major_ver}.{minor_ver}",
        "staff_id": staff_id,
        "codename": codename,
        "time_of_incident": str(time_of_incident),
        "summary": summary,
        "files": saved_files,
    }

    draft_path = os.path.join(version_folder, "draft.json")
    with open(draft_path, "w") as f:
        json.dump(draft, f, indent=2)

    return draft


# returns a list of all pending drafts to be approved
def list_temp_versions(case_id=None):
    pending = []
    if not os.path.exists(TEMP_DIR):
        return pending

    if case_id is not None:
        case_folders = [f"case_{case_id}"] # if a case no was passed, just that temp
    else:
        case_folders = sorted(os.listdir(TEMP_DIR)) # else every case folder in temp

    for case_name in case_folders:
        case_path = os.path.join(TEMP_DIR, case_name)
        if not os.path.isdir(case_path): # if not a folder then skip, avoids checking junk files like dstore on mac
            continue

        for ver_name in sorted(os.listdir(case_path)):
            draft_path = os.path.join(case_path, ver_name, "draft.json")
            if os.path.exists(draft_path): # if theresa dreaft then read it
                with open(draft_path, "r") as f:
                    draft = json.load(f)
                pending.append(draft) # add it to the list of pending drafts

    return pending


# function that just copy pastes the files from temp to the atual data part and deletes the folder from temp
def approve_temp_version(case_id, version_str):
    version_folder = os.path.join(TEMP_DIR, f"case_{case_id}", f"v{version_str}")
    draft_path = os.path.join(version_folder, "draft.json")

    if not os.path.exists(draft_path):
        print(f"Error! Temp version {version_str} for case {case_id} not found.")
        return None

    with open(draft_path, "r") as f:
        draft = json.load(f)

    approved_folder = os.path.join(APPROVED_DIR, f"case_{case_id}")
    os.makedirs(approved_folder, exist_ok=True)

    # move each file one by one
    moved_paths = []
    for filename in draft["files"]:
        src = os.path.join(version_folder, filename)
        dst = os.path.join(approved_folder, filename)
        shutil.move(src, dst)
        moved_paths.append(os.path.join("case_files", f"case_{case_id}", filename))

    # delete the temp version folder
    shutil.rmtree(version_folder)

    # if the case has no more pending versions, clean up its empty temp folder too
    case_temp_folder = os.path.join(TEMP_DIR, f"case_{case_id}")
    if os.path.exists(case_temp_folder) and len(os.listdir(case_temp_folder)) == 0:
        os.rmdir(case_temp_folder)

    draft["approved_files"] = moved_paths
    return draft


# if not approved then delete the folder to keep directory clean
def reject_temp_version(case_id, version_str):
    version_folder = os.path.join(TEMP_DIR, f"case_{case_id}", f"v{version_str}")

    if not os.path.exists(version_folder):
        print(f"Error! Temp version {version_str} for case {case_id} not found.")
        return False

    shutil.rmtree(version_folder)

    case_temp_folder = os.path.join(TEMP_DIR, f"case_{case_id}")
    if os.path.exists(case_temp_folder) and len(os.listdir(case_temp_folder)) == 0:
        os.rmdir(case_temp_folder)

    return True

