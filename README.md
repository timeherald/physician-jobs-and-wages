# Physician jobs and wages

Selected US job leads and published wage statistics. Check the original employer listing for availability, eligibility, hours, guaranteed pay, incentives and closing dates. Silence about pay or schedule means unknown.

## Downloads and sources

- [Federal jobs and wages](editions/latest.json). [USAJOBS historical announcements](https://developer.usajobs.gov/api-reference/get-api-historicjoa) open to the public when checked, filtered to selected physician titles and single locations. Original listing at https://www.usajobs.gov/job/ followed by the control number. Annual ranges are advertised rates. Many listings are VA positions. Counts measure announcements, which may overlap. Unofficial, without OPM endorsement.
- [Bureau of Labor Statistics OEWS](https://www.bls.gov/oes/tables.htm). May of the specified survey year. Annual employee wages for 15 occupations. National and five-point state arrays are percentiles 10, 25, 50, 75 and 90. Three-point state arrays give 10, 50 and 90. Bounded or unpublished values are omitted. These cross-sectional estimates cannot predict starting offers, practice income or total compensation. [BLS terms](https://www.bls.gov/bls/blsterms.htm).
- [YubHub sample](editions/yubhub.json). [Data by YubHub](https://yubhub.co), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Selected structured fields from US searches filtered by physician title and recruiting site. Publication dates unknown. No employer descriptions.
- [Headcount Labs sample](editions/headcount.json). A separate filtered database from [Headcount Labs](https://headcountlabs.com), [remote healthcare](https://github.com/HeadcountLabs/remote-healthcare-jobs) and [pay transparency](https://github.com/HeadcountLabs/pay-transparency-jobs). Available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) with provider values under [DbCL 1.0](https://opendatacommons.org/licenses/dbcl/1-0/). Job locations from [GeoNames](https://www.geonames.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Company details © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and [Overture Maps](https://overturemaps.org/). Original employer descriptions excluded.

The board samples are limited, overlap and can be concentrated in one employer or state. Only selected recruiting domains are included. Board pay figures are omitted. No provider endorses this project.

## Update process

GitHub Actions targets 13:30 UTC daily on the standard public Linux runner. A manual run is available. The public repository, main branch and activation flag are required. The runner uses its built-in temporary write permission only for this repository. Readers need no key. No external packages, paid services or application credentials.

The checked date is UTC. Federal open and close dates use Eastern time. A failed update keeps the previous date. Ignore jobs after 48 hours and recheck the employer directly. Check each source independently. Scheduling can be delayed.

The initial wage edition comes from the official workbook. A [BLS public API](https://www.bls.gov/developers/api_signature.htm) sweep checks four jurisdictions per collection day, within the unregistered query budget. Pending data are incomplete. Use only the full wage edition in latest.json. A new edition requires all 50 states plus DC and a matching national release. A sweep normally takes 13 collection days and repeats about every 28 days.
