// SPDX-License-Identifier: GPL-2.0-only
// This file was generated entirely by AI.
// It has not been reviewed line by line by a human.

/* Exercise the prepared lease database, expiry, file and DNS paths. Only
 * the clocks and the interfaces to the rest of the server are simulated.
 * Run through test_network_patches.py in a private temporary directory.
 */
#define clock_gettime fixture_clock_gettime
#include "lease.c"
#undef clock_gettime
#include <assert.h>

static struct timespec boot = { 60, 900000000 }, wall = { 1700000000, 100000000 };
static time_t alarm_at, name_expires;
static int clock_reads, refreshes;
static char address[ADDRSTRLEN];
struct daemon *daemon = &(struct daemon){ .port = 53, .addrbuff = address };

int fixture_clock_gettime(clockid_t id, struct timespec *ts)
{
  assert(id == CLOCK_REALTIME || id == CLOCK_BOOTTIME);
  *ts = id == CLOCK_REALTIME ? wall : boot;
  clock_reads++;
  return 0;
}

void my_syslog(int priority, const char *format, ...) { abort(); }
int poll_check(int fd, short event) { return 0; }
void send_alarm(time_t when, time_t now) { alarm_at = when; }
void cache_unhash_dhcp(void) { refreshes++; name_expires = 0; }
void cache_add_dhcp_entry(char *host, int family, union all_addr *addr, time_t when)
{
  assert(family == AF_INET && !strcmp(host, "client"));
  name_expires = when;
}

static void advance(int elapsed, int step)
{
  boot.tv_sec += elapsed;
  wall.tv_sec += elapsed + step;
  assert(lease_clock_check(wall.tv_sec) == wall.tv_sec);
}

static void check(time_t remaining)
{
  unsigned long saved;
  char line[256];
  time_t expected = wall.tv_sec + remaining;

  assert(leases && leases->expires == expected);
  assert(name_expires == expected && alarm_at == expected);
  assert(leases->next && leases->next->expires == 0);
  rewind(daemon->lease_stream);
  assert(fgets(line, sizeof(line), daemon->lease_stream));
  assert(sscanf(line, "%lu", &saved) == 1 && saved == (unsigned long)expected);
  assert(strstr(line, " 192.0.2.10 client *\n"));
  assert(fgets(line, sizeof(line), daemon->lease_stream) && !strncmp(line, "0 ", 2));
  assert(!fgets(line, sizeof(line), daemon->lease_stream));
}

int main(void)
{
  struct dhcp_lease permanent = { 0 };
  struct dhcp_lease active = { .hostname = "client", .next = &permanent };
  struct dhcp_lease expired = { .expires = wall.tv_sec + 200, .next = &active };
  time_t now = wall.tv_sec;

  assert(setenv("DNSMASQ_LEASE_CLOCK", "clock", 1) == 0);
  daemon->lease_stream = fopen("leases", "w+");
  assert(daemon->lease_stream);
  assert(inet_pton(AF_INET, "192.0.2.10", &active.addr) == 1);
  leases = &expired;
  lease_clock_init(&now);
  lease_set_expires(&active, 43200, now);

  /* No timerfd event is necessary if the step races with poll(). */
  advance(300, 939 * 60);
  assert(old_leases == &expired && leases == &active);
  check(42900);
  int reads = clock_reads;
  advance(0, 0);
  assert(clock_reads == reads && refreshes == 1);
  advance(11, -80000);
  check(42889);

  /* Ten corrections of 1.6 seconds move the wall by 16 seconds. */
  for (int i = 0; i < 10; i++)
    {
      wall.tv_nsec += 600000000;
      if (wall.tv_nsec >= 1000000000)
        {
          wall.tv_sec++;
          wall.tv_nsec -= 1000000000;
        }
      advance(1, 1);
    }
  check(42879);

  /* A half-second correction must not alternate between +1 and -1
   * at each subsequent sample. */
  wall.tv_nsec += 500000000;
  advance(1, 0);
  int after_step = refreshes;
  advance(1, 0);
  advance(1, 0);
  assert(refreshes == after_step);

  /* Restore from the same file across a stop and a backwards step.
   * An expired lease must not become valid again. */
  expired.expires = wall.tv_sec + 3;
  expired.next = leases;
  old_leases = NULL;
  leases = &expired;
  lease_set_expires(&active, 3600, wall.tv_sec);
  lease_update_file(wall.tv_sec);
  boot.tv_sec += 10;
  wall.tv_sec += 10 - 45678;
  now = wall.tv_sec;
  if (clock_fd >= 0)
    close(clock_fd);
  assert(close(stamp_fd) == 0);
  epoch_ms = INT64_MIN;
  lease_clock_init(&now);
  assert(old_leases == &expired && leases == &active);
  lease_update_file(now);
  lease_update_dns(0);
  check(3590);

  /* A replacement database is already in the current time base. */
  assert(close(stamp_fd) == 0);
  if (clock_fd >= 0)
    close(clock_fd);
  FILE *other = fopen("other", "w+");
  assert(other);
  fclose(daemon->lease_stream);
  daemon->lease_stream = other;
  epoch_ms = INT64_MIN;
  wall.tv_sec += 90000;
  now = wall.tv_sec;
  active.expires = now + 120;
  lease_clock_init(&now);
  assert(active.expires == now + 120);
  advance(120, -86400);
  assert(leases == &permanent && !permanent.expires && !name_expires);
  assert(alarm_at == 0);
  if (clock_fd >= 0)
    close(clock_fd);
  assert(close(stamp_fd) == 0);
  /* A custom lease path may coincide with the instance clock path. */
  assert(setenv("DNSMASQ_LEASE_CLOCK", "other", 1) == 0);
  epoch_ms = INT64_MIN;
  now = wall.tv_sec;
  lease_clock_init(&now);
  assert(stamp_fd == -1);
  rewind(other);
  assert(fgetc(other) == '0');
  if (clock_fd >= 0)
    close(clock_fd);
  fclose(other);
  return 0;
}
