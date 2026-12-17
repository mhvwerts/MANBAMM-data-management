#!/usr/bin/env python3
"""
This script scans the directory tree for *.eml files and extracts the 
fields "Date", "From", "To", "Subject" from the message header. Then, it
renames all these files such that their names have the form 
`date(sortable) + subject + from.eml`

Usage: eml_renamer.py [-h] [-r] [--dry-run] directory

Created in January 2017, major update February 2020, 
further improvements December 2026
"""

import argparse
import os
import os.path
from email import message_from_binary_file
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
import re


# Maximum number of characters of the subject used in the new filename
MAX_SUBJECT_CHARS = 80

def fulldecode(headdata):
    retstr = ''
    if headdata: # this catches if headdata is NoneType (no data)
        try:
            for (sstr,senc) in decode_header(headdata):
                if senc:
                    retstr+=str(sstr,senc)
                else:
                    if type(sstr)==bytes:
                        retstr+=' '+str(sstr.decode('ascii'))
                    elif type(sstr)==str:
                        retstr+=sstr
                    else:
                        retstr+=' ???'
        except: 
            # if all else fails 
            # (we should actually only catch the 'unknown 8-bit'
            # encoding error)
            retstr=headdata.__str__()
    return retstr.strip()

def getaddress(headdata):
    """
    Return only the e-mail address from a raw (not yet decoded) header.

    Falls back to the whole decoded header if no address can be found.
    """
    if headdata:
        # parse before decoding: a decoded display name may contain
        # commas or brackets that confuse the address parser
        addr = parseaddr(str(headdata))[1]
        if '@' in addr:
            return addr
    return fulldecode(headdata)

def getdatetime(datestr):
    if datestr:
        retobj=parsedate_to_datetime(datestr)
    else:
        retobj=None
    return retobj    

# Characters not allowed on some filesystems, and their replacements
_FIXCHARS = str.maketrans(r'<>:"/\|?*', r"[]-'____x")

# Device names reserved by Windows, with or without an extension
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'} | {
    f'{dev}{n}' for dev in ('COM', 'LPT') for n in '123456789¹²³'
}


def cleanname(fname, max_bytes=255):
    """
    Clean up an intended filename for cross-filesystem compatibility.

    The following steps are applied in order:

    1. Remove control characters (code point below 32).
    2. Replace problematic characters:
       ``<`` -> ``[``,  ``>`` -> ``]``,  ``:`` -> ``-``,  ``"`` -> ``'``,
       ``/``, ``\\``, ``|``, ``?`` -> ``_``,  ``*`` -> ``x``
    3. Strip leading whitespace, and trailing whitespace and dots.
    4. Replace a leading ``..`` by ``dotdot_``, or a leading ``.``
       by ``dot_``.
    5. Cut the end of the name so that its UTF-8 encoding is at most
       `max_bytes` long, then strip trailing whitespace and dots again.

    Parameters
    ----------
    fname : str
        Intended filename (a single name, not a path).
    max_bytes : int, optional
        Maximum length of the result in UTF-8 bytes (default 255).

    Returns
    -------
    str
        The cleaned filename.

    Raises
    ------
    ValueError
        If the result is empty or is a name reserved by Windows.
    """
    name = ''.join(c for c in fname if ord(c) >= 32)
    name = name.translate(_FIXCHARS).strip()
    # Repeat until neither dots nor whitespace are left at the end
    while name.endswith('.') or name != name.rstrip():
        name = name.rstrip().rstrip('.')

    if name.startswith('..'):
        name = 'dotdot_' + name[2:]
    elif name.startswith('.'):
        name = 'dot_' + name[1:]

    # 'ignore' drops a multi-byte character that was cut in half
    name = name.encode('utf-8')[:max_bytes].decode('utf-8', 'ignore')
    while name.endswith('.') or name != name.rstrip():
        name = name.rstrip().rstrip('.')

    if not name:
        raise ValueError(f'Empty filename after cleaning: {fname!r}')
    if name.split('.')[0].rstrip().upper() in _RESERVED:
        raise ValueError(f'Filename is reserved by Windows: {fname!r}')

    return name



def parse_args():
    """Parse the command-line arguments."""
    parser = argparse.ArgumentParser(
        description='Rename .eml files to "date subject (from).eml".')
    parser.add_argument('directory', help='directory to scan')
    parser.add_argument('-r', '--recursive', action='store_true',
                        help='also scan all subdirectories')
    parser.add_argument('--dry-run', action='store_true',
                        help='only show what would be renamed, without prompting')
    args = parser.parse_args()
    if not os.path.isdir(args.directory):
        parser.error(f'not a directory: {args.directory}')
    return args


#%% MAIN CODE
print()
print("MANBAMM's e-mail renamer v1.1")
print('===========')


args = parse_args()

p = re.compile('[0-9]{4,4}-[0-9]{2,2}-[0-9]{2,2} [0-9]{2,2}h[0-9]{2,2}')

if args.dry_run:
    dryrun=True
else:
    dryrunstr=input('This will rename all .eml files. Dry run (YES, no)? ')
    dryrun=True
    if dryrunstr.lower()=='n' or dryrunstr.lower()=='no':
        dryrun=False
        print('***WARNING***')
        print('WET RUN SELECTED: FILES WILL BE RENAMED!')
        print('KILL QUICKLY IF YOU DO NOT WANT THIS')
        input('(enter...)')

icnt=0
jcnt=0
ecnt=0
lcnt=0
fcnt = 0

scanlist = []
for (root,dirs,filenames) in os.walk(args.directory):
    if not args.recursive:
        dirs.clear() # do not descend into subdirectories
    for fn in filenames:
        fcnt += 1
        stem,ext = os.path.splitext(fn)
        if ext.lower() == '.eml':
            icnt += 1
            scanlist.append(os.path.join(root,fn))

print('===========')
print('SCAN REPORT')
print('===========')
print('Total number of files:',fcnt)
print('Files with .eml extension',icnt)
print('===========')


renamelist = []
for fname in scanlist:
    #print('*** ',fname)
    head,tail=os.path.split(fname)
    #print('*** ',tail)
    if p.fullmatch(tail[0:16]):
        lcnt+=1
        #print('     already fmtd')
    else:
        f = open(fname,'rb')
        message = message_from_binary_file(f)
        good_email = False
        msgdate=fulldecode(message['date'])
        #print(msgdate)
        msgdatetime=getdatetime(msgdate)
        if msgdatetime is None:
            #print('       NO DATETIME')
            ecnt += 1
        else:
            #print('      ',msgdatetime.strftime('%Y-%m-%d %Hh%M'))
            good_email = True
        msgfrom=getaddress(message['from'])
        # print(msgfrom)
        msgto=fulldecode(message['to'])
        # print(msgto)
        msgsubject=fulldecode(message['subject']) 
        #print(msgsubject)
        f.close()
        if good_email:
            stem = msgdatetime.strftime('%Y-%m-%d %Hh%M') +\
                ' ' + msgsubject[:MAX_SUBJECT_CHARS].rstrip() + ' [' + msgfrom + ']'
            # reserve room for the extension within a 255 byte limit
            newname = cleanname(stem, max_bytes=255-len('.eml')) + '.eml'
            fnewname=os.path.join(head,newname)
            #print(fnewname)
            renamelist.append((fname,fnewname))
            jcnt+=1
        # print()
        
print(icnt,'eml files; ',lcnt,'already OK;',jcnt,'to be renamed; ', ecnt,'e-mail decode errors')
print('===========')

for fname,fnewname in renamelist:
    print(fname)
    print('===> ',fnewname)
    if dryrun:
        pass
    else:
        if os.path.exists(fnewname):
            # os.rename would silently overwrite on Linux and macOS
            print('**SKIPPED: target already exists**')
        else:
            print('!RENAME!')
            try:
                os.rename(fname,fnewname)
            except OSError as err:
                print('**ERROR**', err)
    print('')
