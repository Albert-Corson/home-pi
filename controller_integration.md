# Epic: Discord Spotify Controller Integration

**Goal:** Enable Discord users to control Raspotify playback through bot commands, allowing them to send Spotify links and manage playback directly from Discord.

**Success Criteria:**
- Users can send Spotify links (tracks/playlists/albums) to bot
- Bot controls Raspotify via Spotify API
- Audio streaming continues through existing ALSA loopback
- System remains within Pi Zero 2 W resource constraints

---

## Story 1: Spotify API Setup & Authentication
**Priority:** High | **Est:** 2 hours

**Description:**
Set up Spotify Developer application and implement OAuth authentication flow for API access.

**Acceptance Criteria:**
- Spotify Developer app created with proper credentials
- Authentication flow successfully generates and stores tokens
- Bot can retrieve list of available Spotify devices
- Credentials stored securely and excluded from version control

**Tasks:**
- Create Spotify Developer application at developer.spotify.com
- Configure redirect URI and required scopes
- Install spotipy library (`pip3 install spotipy`)
- Implement authentication with token caching
- Create secure config management (environment variables or config file)
- Test device discovery API call

---

## Story 2: Core Playback Control Commands
**Priority:** High | **Est:** 4 hours

**Description:**
Implement basic Discord commands to control Raspotify playback including play, pause, resume, and skip.

**Acceptance Criteria:**
- `!play <spotify_link>` starts playback on Raspotify device
- Supports track, album, and playlist URLs
- `!pause`, `!resume`, `!skip`, `!previous` commands work correctly
- Bot provides clear feedback for all commands
- Handles device not found errors gracefully

**Tasks:**
- Create helper function to locate Raspotify device by name
- Implement Spotify URL/URI parsing for tracks, albums, playlists
- Build !play command with device targeting
- Implement transport control commands (pause/resume/skip/previous)
- Add error handling for invalid links and missing device
- Create user-friendly Discord response messages

---

## Story 3: Enhanced Playback Features
**Priority:** Medium | **Est:** 3 hours

**Description:**
Add advanced playback features including now playing display, queue management, volume control, and playback modes.

**Acceptance Criteria:**
- `!np` shows current track with artist, album, and progress
- `!queue <link>` adds tracks to playback queue
- `!volume <0-100>` controls Raspotify volume
- `!shuffle` and `!repeat` toggle playback modes
- All commands display current state when called without parameters

**Tasks:**
- Implement now playing command with rich embed formatting
- Add album artwork thumbnails to embeds
- Create queue management functionality
- Build volume control with validation (0-100 range)
- Implement shuffle and repeat mode toggles
- Format all responses as Discord embeds with appropriate colors/emojis

---

## Story 4: User Experience & Help System
**Priority:** Medium | **Est:** 2 hours

**Description:**
Improve command usability with comprehensive help documentation and flexible input handling.

**Acceptance Criteria:**
- `!spotify help` displays all available commands with examples
- Commands accept multiple Spotify link formats
- Input is case-insensitive
- Error messages provide actionable suggestions
- Visual feedback uses emojis and color-coded embeds

**Tasks:**
- Create comprehensive help command with usage examples
- Implement flexible URL parsing (various formats, query parameters)
- Add case-insensitive command handling
- Enhance error messages with troubleshooting hints
- Standardize Discord embed formatting across all commands

---

## Story 5: Resource Optimization & Performance
**Priority:** High | **Est:** 3 hours

**Description:**
Optimize bot to run efficiently within Pi Zero 2 W constraints while maintaining all existing services.

**Acceptance Criteria:**
- Combined services (bot + Raspotify + Pi-hole) stay under 400MB RAM
- No performance degradation in audio streaming
- API calls are minimized through caching
- Bot remains responsive under load
- No memory leaks during extended operation

**Tasks:**
- Implement device ID caching to reduce API calls
- Add rate limiting to prevent API spam
- Profile memory usage with all services running
- Optimize token storage and refresh logic
- Test system stability during 24+ hour operation
- Monitor with htop during peak usage

---

## Story 6: Error Handling & Reliability
**Priority:** High | **Est:** 2 hours

**Description:**
Implement robust error handling and recovery mechanisms for network issues, API failures, and device state changes.

**Acceptance Criteria:**
- Bot handles Spotify API disconnections gracefully
- Token refresh works automatically without user intervention
- Clear error messages when Raspotify device is inactive
- Failed API calls retry with exponential backoff
- Bot logs errors for debugging without exposing credentials

**Tasks:**
- Implement automatic reconnection logic for API failures
- Add token expiration handling and auto-refresh
- Create device availability checking before command execution
- Build retry logic with exponential backoff for transient failures
- Set up error logging to separate file
- Ensure no credentials appear in logs

---

## Story 7: Security & Access Control
**Priority:** Medium | **Est:** 2 hours

**Description:**
Implement permission system and rate limiting to prevent abuse and ensure secure operation.

**Acceptance Criteria:**
- Per-user command cooldowns prevent spam
- Optional role-based permissions for sensitive commands
- Credentials protected with proper file permissions
- Rate limiting respects Spotify API limits
- No security vulnerabilities in credential handling

**Tasks:**
- Implement per-user cooldowns (e.g., 5 seconds between commands)
- Add optional Discord role restrictions for admin commands
- Secure credential storage with chmod 600 on config files
- Implement API rate limit tracking and queuing
- Document secure deployment practices
- Test permission system with multiple users

---

## Story 8: Documentation & Deployment
**Priority:** Medium | **Est:** 2 hours

**Description:**
Create comprehensive documentation and update systemd service for production deployment.

**Acceptance Criteria:**
- README includes setup instructions for Spotify API integration
- All commands documented with examples
- Code has docstrings and inline comments
- Systemd service updated and tested
- Troubleshooting guide covers common issues

**Tasks:**
- Update README with Spotify Developer app setup steps
- Create command reference guide with examples
- Add docstrings to all functions
- Document configuration options and environment variables
- Update systemd service file if needed
- Write troubleshooting section for common errors
- Test service auto-start on reboot

---

## Story 9: Integration Testing & Validation
**Priority:** High | **Est:** 3 hours

**Description:**
Comprehensive testing of all features working together with existing services on the Pi.

**Acceptance Criteria:**
- All commands tested with various input formats
- Multi-user concurrent usage works correctly
- No conflicts with existing Raspotify/Pi-hole services
- Audio streaming quality remains consistent
- System stable during 24+ hour continuous operation

**Tasks:**
- Test all commands with tracks, albums, playlists
- Verify error handling for invalid inputs
- Test concurrent usage with multiple Discord users
- Validate no conflicts with manual Spotify app control
- Monitor system resources during extended operation
- Test switching between bot control and Spotify app
- Verify logs for unexpected errors or warnings

---

**Total Estimated Effort:** 23 hours

**Dependencies:**
- Story 1 must complete before all others
- Story 2 must complete before Stories 3-4
- Story 5 should run parallel to Stories 6-7
- Stories 8-9 are final validation steps