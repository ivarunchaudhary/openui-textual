Source demo/setup.tape
Type@1ms `openui-textual chat --base-url "$DEMO_BASE_URL" --model "$DEMO_MODEL"`
Enter
Sleep 1200ms
Tab
Type@8ms "Build a production health dashboard. Show availability, request latency, and a weekday traffic bar chart."
Show
Sleep 1200ms
Enter
Sleep 48s
Hide
Ctrl+q
Sleep 300ms
Type@1ms "exit"
Enter
