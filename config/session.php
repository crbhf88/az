<?php
// Serialize session writes so a concurrent status poll cannot restore a logged-out session.
return ['block'=>true, 'block_store'=>'redis', 'block_lock_seconds'=>45, 'block_wait_seconds'=>40];
