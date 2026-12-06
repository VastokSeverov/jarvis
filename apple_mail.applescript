-- Used by tools/outlook.py: returns recent emails of one Mail account (read-only).
-- args: account name, minutes back, max messages
on run argv
	set accName to item 1 of argv
	set mins to (item 2 of argv) as integer
	set maxN to (item 3 of argv) as integer
	set fs to character id 30
	set ms to character id 29
	set out to ""
	tell application "Mail"
		set acc to account accName
		set mb to missing value
		repeat with nm in {"Inbox", "INBOX"}
			try
				set mb to mailbox (nm as text) of acc
				exit repeat
			end try
		end repeat
		if mb is missing value then error "No Inbox found in Mail account " & accName
		set cutoff to (current date) - (mins * minutes)
		set msgs to (messages of mb whose date received > cutoff)
		set n to 0
		repeat with m in msgs
			set n to n + 1
			if n > maxN then exit repeat
			set c to ""
			try
				set c to content of m
			end try
			if length of c > 4000 then set c to text 1 thru 4000 of c
			set d to date received of m
			set ds to (year of d as text) & "-" & (text -2 thru -1 of ("0" & ((month of d) as integer))) & "-" & (text -2 thru -1 of ("0" & (day of d)))
			set out to out & (id of m as text) & fs & (subject of m) & fs & (sender of m) & fs & ds & fs & ((read status of m) as text) & fs & c & ms
		end repeat
	end tell
	return out
end run
